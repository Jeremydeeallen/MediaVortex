# see Docs/superpowers/plans/2026-12-02-high-bitrate-replace-flow.md section 2 -- backup a file, drive it through Transcode + AudioFix via the production AddJob API, compare source vs output
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from decimal import Decimal

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO_ROOT)

from Core.Database.DatabaseService import DatabaseService
from Core.Path.LocalPath import LocalBasename, LocalExists, LocalGetSize, LocalJoin
from Core.Path.Path import Path
from Core.Path.Worker import Worker

DEFAULT_SERVER = 'http://10.0.0.49:5000'
DEFAULT_BACKUP_ROOT = r'D:\MediaVortexBackup'
DEFAULT_WORKER = 'I9-2024'
FFMPEG_DIR = LocalJoin(REPO_ROOT, 'FFmpegMaster', 'bin')
POLL_SECONDS = 15
CHUNK = 16 * 1024 * 1024


def _Json(Value):
    if isinstance(Value, Decimal):
        return float(Value)
    if isinstance(Value, datetime):
        return Value.isoformat()
    return str(Value)


def _Now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _Say(Text):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {Text}", flush=True)


def MediaFileRow(Db, MediaFileId):
    Rows = Db.ExecuteQuery(
        "SELECT Id, StorageRootId, RelativePath, FileName, SizeMB, DurationMinutes, VideoBitrateKbps, Resolution, FrameRate, Codec, "
        "AudioCodec, AudioChannels, AudioBitrateKbps, SourceIntegratedLufs, SourceTruePeakDbtp, AssignedProfile, WorkBucket, "
        "VideoCompliantReason, AudioCompliantReason, TranscodedByMediaVortex FROM MediaFiles WHERE Id = %s",
        (int(MediaFileId),),
    )
    if not Rows:
        raise SystemExit(f"[FAIL] MediaFiles row {MediaFileId} not found")
    return dict(Rows[0])


def Attempts(Db, MediaFileId):
    Rows = Db.ExecuteQuery(
        "SELECT Id, ProcessingMode, ProfileName, WorkerName, Success, ErrorMessage, VideoBitrateKbps, Vmaf, Disposition, DispositionReason, "
        "FileReplaced, OldSizeBytes, NewSizeBytes, TranscodeDurationSeconds, AttemptDate, CompletedDate, AudioTracksEmittedJson "
        "FROM TranscodeAttempts WHERE MediaFileId = %s ORDER BY Id",
        (int(MediaFileId),),
    )
    return [dict(R) for R in Rows]


def QueueState(Db, MediaFileId):
    Rows = Db.ExecuteQuery(
        "SELECT Id, Status, ProcessingMode, ClaimedBy FROM TranscodeQueue WHERE MediaFileId = %s ORDER BY Id DESC LIMIT 1",
        (int(MediaFileId),),
    )
    return dict(Rows[0]) if Rows else None


def TranscodeWorkers(Db):
    Rows = Db.ExecuteQuery(
        "SELECT WorkerName, nvenccapable, qsvcapable FROM Workers WHERE Enabled AND Status = 'Online' AND TranscodeEnabled ORDER BY WorkerName"
    )
    return [dict(R) for R in Rows]


def LocalPathOf(Row, W):
    return Path.FromPair(int(Row['StorageRootId']), Row['RelativePath']).Resolve(W)


def Sha256(FilePath):
    H = hashlib.sha256()
    with open(FilePath, 'rb') as F:
        while True:
            Block = F.read(CHUNK)
            if not Block:
                break
            H.update(Block)
    return H.hexdigest()


def CopyWithHash(Src, Dest):
    H = hashlib.sha256()
    Bytes = 0
    Started = time.time()
    with open(Src, 'rb') as In, open(Dest, 'wb') as Out:
        while True:
            Block = In.read(CHUNK)
            if not Block:
                break
            H.update(Block)
            Out.write(Block)
            Bytes += len(Block)
    return {'Bytes': Bytes, 'Sha256': H.hexdigest(), 'Seconds': round(time.time() - Started, 1)}


def Backup(Db, W, MediaFileId, BackupRoot):
    Row = MediaFileRow(Db, MediaFileId)
    Src = LocalPathOf(Row, W)
    if not LocalExists(Src):
        raise SystemExit(f"[FAIL] source not reachable from this host: {Src}")
    Dir = LocalJoin(BackupRoot, str(MediaFileId))
    os.makedirs(Dir, exist_ok=True)
    Dest = LocalJoin(Dir, LocalBasename(Src))
    _Say(f"backup {Src} -> {Dest} ({LocalGetSize(Src) / 1e6:.0f} MB)")
    Copied = CopyWithHash(Src, Dest)
    DestSha = Sha256(Dest)
    if DestSha != Copied['Sha256'] or LocalGetSize(Dest) != Copied['Bytes']:
        raise SystemExit(f"[FAIL] backup verification failed: source sha {Copied['Sha256']} dest sha {DestSha}")
    Manifest = {'TakenAt': _Now(), 'MediaFile': Row, 'SourceLocalPath': Src, 'BackupPath': Dest, 'Bytes': Copied['Bytes'],
                'Sha256': DestSha, 'CopySeconds': Copied['Seconds'], 'PriorAttemptIds': [A['Id'] for A in Attempts(Db, MediaFileId)]}
    _WriteJson(LocalJoin(Dir, 'manifest.json'), Manifest)
    _Say(f"backup verified sha256={DestSha[:16]} in {Copied['Seconds']} s")
    return Manifest


def _WriteJson(FilePath, Doc):
    with open(FilePath, 'w', encoding='utf-8') as F:
        json.dump(Doc, F, indent=2, default=_Json)


def _ReadJson(FilePath):
    with open(FilePath, 'r', encoding='utf-8') as F:
        return json.load(F)


def Enqueue(Server, MediaFileId, ProfileId, Priority, ForceAdd):
    Body = {'MediaFileId': int(MediaFileId), 'ProfileId': int(ProfileId), 'Priority': int(Priority)}
    if ForceAdd:
        Body['ForceAdd'] = True
    Req = urllib.request.Request(f"{Server}/api/TranscodeQueue/AddJob", data=json.dumps(Body).encode('utf-8'),
                                 headers={'Content-Type': 'application/json'}, method='POST')
    try:
        with urllib.request.urlopen(Req, timeout=60) as Resp:
            Result = json.loads(Resp.read().decode('utf-8'))
    except urllib.error.HTTPError as E:
        Result = {'Success': False, 'Message': f"HTTP {E.code}: {E.read().decode('utf-8', 'replace')[:300]}"}
    _Say(f"AddJob {Body} -> {json.dumps(Result)[:300]}")
    return Result


def _Terminal(A):
    if A['Success'] is None:
        return False
    if A['Success'] is False:
        return True
    if A['Disposition'] in (None, 'Pending'):
        return False
    return bool(A['FileReplaced']) or A['Disposition'] != 'Replace'


def _StateLine(A):
    return (f"attempt {A['Id']} {A['ProcessingMode']} on {A['WorkerName']}: success={A['Success']} disposition={A['Disposition']} "
            f"reason={A['DispositionReason']} vmaf={A['Vmaf']} replaced={A['FileReplaced']} err={A['ErrorMessage']}")


def Wait(Db, MediaFileId, PriorAttemptIds, Minutes):
    Deadline = time.time() + Minutes * 60
    Last = None
    while True:
        New = [A for A in Attempts(Db, MediaFileId) if A['Id'] not in PriorAttemptIds]
        Transcode = next((A for A in reversed(New) if A['ProcessingMode'] == 'Transcode'), None)
        AudioFix = next((A for A in reversed(New) if A['ProcessingMode'] == 'AudioFix'), None)
        if Transcode is None:
            Line = f"queue: {QueueState(Db, MediaFileId)}"
        else:
            Line = _StateLine(Transcode)
            if AudioFix is not None:
                Line += ' | ' + _StateLine(AudioFix)
        if Line != Last:
            _Say(Line)
            Last = Line
        if Transcode is not None and _Terminal(Transcode) and QueueState(Db, MediaFileId) is None:
            if not Transcode['FileReplaced']:
                return {'Outcome': 'transcode_not_replaced', 'Transcode': Transcode, 'AudioFix': None}
            if AudioFix is not None and _Terminal(AudioFix):
                return {'Outcome': 'complete' if AudioFix['FileReplaced'] else 'audiofix_not_replaced', 'Transcode': Transcode, 'AudioFix': AudioFix}
        if time.time() > Deadline:
            return {'Outcome': 'timeout', 'Transcode': Transcode, 'AudioFix': AudioFix}
        time.sleep(POLL_SECONDS)


def Probe(FilePath):
    Out = subprocess.run([LocalJoin(FFMPEG_DIR, 'ffprobe.exe'), '-v', 'error', '-print_format', 'json', '-show_format', '-show_streams', FilePath],
                         capture_output=True, text=True, timeout=120)
    if Out.returncode != 0:
        raise SystemExit(f"[FAIL] ffprobe {FilePath}: {Out.stderr.strip()}")
    return json.loads(Out.stdout)


def Loudness(FilePath, AudioIndex):
    Out = subprocess.run([LocalJoin(FFMPEG_DIR, 'ffmpeg.exe'), '-hide_banner', '-nostats', '-i', FilePath, '-map', f"0:a:{AudioIndex}",
                          '-af', 'ebur128=peak=true', '-f', 'null', '-'], capture_output=True, text=True, timeout=3600)
    Tail = Out.stderr[Out.stderr.rfind('Summary:'):]
    def Grab(Pattern):
        M = re.search(Pattern, Tail)
        return float(M.group(1)) if M else None
    return {'IntegratedLufs': Grab(r'I:\s+(-?\d+\.\d+) LUFS'), 'Lra': Grab(r'LRA:\s+(-?\d+\.\d+) LU'), 'TruePeakDbtp': Grab(r'Peak:\s+(-?\d+\.\d+) dBFS')}


def Describe(FilePath):
    P = Probe(FilePath)
    Fmt = P['format']
    Video = next(S for S in P['streams'] if S['codec_type'] == 'video')
    Audios = [S for S in P['streams'] if S['codec_type'] == 'audio']
    Num, Den = Video.get('r_frame_rate', '0/1').split('/')
    Doc = {
        'Path': FilePath, 'Bytes': int(Fmt['size']), 'DurationSeconds': round(float(Fmt['duration']), 1), 'OverallKbps': round(int(Fmt['bit_rate']) / 1000),
        'VideoCodec': Video['codec_name'], 'Width': Video['width'], 'Height': Video['height'], 'Fps': round(int(Num) / int(Den), 3), 'PixFmt': Video.get('pix_fmt'),
        'VideoKbps': round(int(Video['bit_rate']) / 1000) if Video.get('bit_rate') else None, 'Audio': [],
    }
    for I, S in enumerate(Audios):
        Track = {'Index': I, 'Codec': S['codec_name'], 'Channels': S.get('channels'), 'Kbps': round(int(S['bit_rate']) / 1000) if S.get('bit_rate') else None,
                 'Title': (S.get('tags') or {}).get('title'), 'Language': (S.get('tags') or {}).get('language'), 'Default': bool((S.get('disposition') or {}).get('default'))}
        Track.update(Loudness(FilePath, I))
        Doc['Audio'].append(Track)
    return Doc


def Compare(Db, W, MediaFileId, BackupRoot):
    Dir = LocalJoin(BackupRoot, str(MediaFileId))
    Manifest = _ReadJson(LocalJoin(Dir, 'manifest.json'))
    Row = MediaFileRow(Db, MediaFileId)
    Current = LocalPathOf(Row, W)
    New = [A for A in Attempts(Db, MediaFileId) if A['Id'] not in Manifest['PriorAttemptIds']]
    if not any(A['FileReplaced'] for A in New):
        for A in New:
            _Say(_StateLine(A))
        raise SystemExit("[STOP] no attempt since the backup has replaced the file; nothing to compare yet")
    _Say(f"probing backup {Manifest['BackupPath']}")
    Before = Describe(Manifest['BackupPath'])
    _Say(f"probing current {Current}")
    After = Describe(Current)
    Report = {'GeneratedAt': _Now(), 'MediaFileId': MediaFileId, 'Before': Before, 'After': After, 'Attempts': New, 'CurrentRow': Row}
    _WriteJson(LocalJoin(Dir, 'report.json'), Report)
    PrintReport(Report)
    print(f"\nRestore by hand: copy {Manifest['BackupPath']} back to its folder under the original name, delete {Current}, run a scan tick.")
    return Report


def PrintReport(R):
    B, A = R['Before'], R['After']
    def Pct(X, Y):
        return f"{(Y - X) / X * 100:+.1f}%" if X else ''
    print("\n== File ==")
    print(f"{'metric':<18}{'before':>22}{'after':>22}{'delta':>10}")
    for Label, Key, Scale in (('size MB', 'Bytes', 1e6), ('overall kbps', 'OverallKbps', 1), ('video kbps', 'VideoKbps', 1), ('duration s', 'DurationSeconds', 1)):
        X, Y = B.get(Key), A.get(Key)
        Xs = f"{X / Scale:,.0f}" if X is not None else '-'
        Ys = f"{Y / Scale:,.0f}" if Y is not None else '-'
        print(f"{Label:<18}{Xs:>22}{Ys:>22}{Pct(X or 0, Y or 0) if X and Y else '':>10}")
    for Label, Key in (('video codec', 'VideoCodec'), ('resolution', None), ('fps', 'Fps'), ('pix fmt', 'PixFmt')):
        X = f"{B['Width']}x{B['Height']}" if Key is None else B.get(Key)
        Y = f"{A['Width']}x{A['Height']}" if Key is None else A.get(Key)
        print(f"{Label:<18}{str(X):>22}{str(Y):>22}")
    print("\n== Audio tracks (ffmpeg ebur128) ==")
    print(f"{'file':<8}{'#':<3}{'codec':<7}{'ch':<4}{'kbps':<6}{'default':<9}{'LUFS':>7}{'LRA':>6}{'TP dBTP':>9}  title")
    for Name, Doc in (('before', B), ('after', A)):
        for T in Doc['Audio']:
            print(f"{Name:<8}{T['Index']:<3}{T['Codec']:<7}{str(T['Channels']):<4}{str(T['Kbps']):<6}{str(T['Default']):<9}{str(T['IntegratedLufs']):>7}{str(T['Lra']):>6}{str(T['TruePeakDbtp']):>9}  {T['Title'] or ''}")
    print("\n== Attempts ==")
    for T in R['Attempts']:
        Secs = T['TranscodeDurationSeconds']
        print(f"{T['Id']} {T['ProcessingMode']:<9} {T['WorkerName']:<15} {T['ProfileName'] or '':<22} kbps={T['VideoBitrateKbps']} vmaf={T['Vmaf']} "
              f"{T['Disposition']}/{T['DispositionReason']} replaced={T['FileReplaced']} wall={Secs}s old={T['OldSizeBytes']} new={T['NewSizeBytes']}")


def Run(Args):
    Db = DatabaseService()
    W = Worker(Name=Args.worker, Platform='Windows', Db=Db)
    Workers = TranscodeWorkers(Db)
    if not Workers:
        raise SystemExit("[FAIL] no Online worker with TranscodeEnabled")
    _Say(f"transcode workers online: {[X['WorkerName'] for X in Workers]}")
    Inflight = [A for A in Attempts(Db, Args.media_file_id) if A['Success'] is None]
    if Inflight:
        raise SystemExit(f"[FAIL] attempt(s) already in flight: {[A['Id'] for A in Inflight]}")
    Manifest = Backup(Db, W, Args.media_file_id, Args.backup_root)
    Result = Enqueue(Args.server, Args.media_file_id, Args.profile_id, Args.priority, Args.force_add)
    Manifest['AddJob'] = Result
    _WriteJson(LocalJoin(Args.backup_root, str(Args.media_file_id), 'manifest.json'), Manifest)
    if not Result.get('Success'):
        raise SystemExit(f"[STOP] admission refused: {Result.get('Message') or Result.get('ErrorMessage')}")
    Outcome = Wait(Db, Args.media_file_id, Manifest['PriorAttemptIds'], Args.wait_minutes)
    _Say(f"outcome: {Outcome['Outcome']}")
    if Outcome['Outcome'] in ('complete', 'audiofix_not_replaced', 'transcode_not_replaced') and Outcome['Transcode'] and Outcome['Transcode']['FileReplaced']:
        Compare(Db, W, Args.media_file_id, Args.backup_root)
    elif Outcome['Outcome'] == 'timeout':
        _Say(f"still running; resume with: py Scripts/Harness/ReplaceFlowHarness.py wait {Args.media_file_id} then compare")
    else:
        _Say("source untouched; nothing to compare. Check for a rejected .ip next to the source.")
    return 0 if Outcome['Outcome'] == 'complete' else 1


def Main():
    P = argparse.ArgumentParser(description='Backup, enqueue, wait and compare one file through Transcode + AudioFix.')
    P.add_argument('command', choices=['run', 'backup', 'enqueue', 'wait', 'compare'])
    P.add_argument('media_file_id', type=int)
    P.add_argument('--profile-id', type=int, help='Profiles.Id to encode with (required for run / enqueue)')
    P.add_argument('--priority', type=int, default=200)
    P.add_argument('--force-add', action='store_true')
    P.add_argument('--server', default=DEFAULT_SERVER)
    P.add_argument('--backup-root', default=DEFAULT_BACKUP_ROOT)
    P.add_argument('--worker', default=DEFAULT_WORKER, help='Workers.WorkerName whose StorageRootResolutions map the shares on this host')
    P.add_argument('--wait-minutes', type=int, default=240)
    Args = P.parse_args()
    if Args.command in ('run', 'enqueue') and Args.profile_id is None:
        P.error('--profile-id is required')
    if Args.command == 'run':
        return Run(Args)
    Db = DatabaseService()
    W = Worker(Name=Args.worker, Platform='Windows', Db=Db)
    if Args.command == 'backup':
        Backup(Db, W, Args.media_file_id, Args.backup_root)
    elif Args.command == 'enqueue':
        Result = Enqueue(Args.server, Args.media_file_id, Args.profile_id, Args.priority, Args.force_add)
        return 0 if Result.get('Success') else 1
    elif Args.command == 'wait':
        Manifest = _ReadJson(LocalJoin(Args.backup_root, str(Args.media_file_id), 'manifest.json'))
        Outcome = Wait(Db, Args.media_file_id, Manifest['PriorAttemptIds'], Args.wait_minutes)
        _Say(f"outcome: {Outcome['Outcome']}")
        return 0 if Outcome['Outcome'] == 'complete' else 1
    elif Args.command == 'compare':
        Compare(Db, W, Args.media_file_id, Args.backup_root)
    return 0


if __name__ == '__main__':
    raise SystemExit(Main())
