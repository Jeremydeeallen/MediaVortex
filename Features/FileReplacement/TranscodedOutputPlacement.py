import os
import ntpath
from typing import Dict, Any, List, Optional
from datetime import datetime, timezone
from Repositories.DatabaseManager import DatabaseManager
from Services.FileManagerService import FileManagerService
from Core.Logging.LoggingService import LoggingService
from Core.Path import Path, Worker, PathError
from Core.Path.LocalPath import LocalBasename, LocalExists, LocalGetSize, LocalGetMTime, LocalSamePath
from Features.AudioNormalization.Measurement.EbuR128MeasurementService import EbuR128MeasurementService
from Features.FileReplacement.FilesystemRenameWithBackup import FilesystemRenameWithBackup
from Features.TranscodeJob.Emit.Plan import PlanFactory
from Features.FileReplacement.PostFlightProcessors.PostFlightRegistry import BuildDefaultRegistry


# directive: filereplacement-uses-path | # see path.S5
class TranscodedOutputPlacement:
    """Owns .ip rename, MediaFiles refresh, original delete; see transcoded-output-placement.feature.md."""

    # directive: transcode-flow-canonical | # see path.C21
    def __init__(self, DatabaseManagerInstance: DatabaseManager = None,
                 FileManagerInstance: FileManagerService = None,
                 FFprobePath: str = None, WorkerName: str = None,
                 worker: Optional[Worker] = None,
                 PostFlightRegistryInstance=None):
        self.DatabaseManager = DatabaseManagerInstance or DatabaseManager()
        self.FileManager = FileManagerInstance or FileManagerService(FFprobePath=FFprobePath)
        self._WorkerName = WorkerName
        self._Worker: Optional[Worker] = worker
        self._PostFlightRegistry = PostFlightRegistryInstance if PostFlightRegistryInstance is not None else BuildDefaultRegistry()

    # directive: transcode-flow-canonical | # see path.C21
    def _GetWorker(self) -> Worker:
        if self._Worker is None:
            self._Worker = Worker.Current(Db=self.DatabaseManager.DatabaseService)
        return self._Worker

    @property
    # directive: transcode-flow-canonical | # see path.C21
    def WorkerName(self) -> str:
        return self._WorkerName if self._WorkerName is not None else self._GetWorker().Name

    # directive: path-class-perfection | # see path.C18
    def _GetStorageRoots(self) -> List[dict]:
        from Core.Path.PathStorageRoots import GetStorageRoots
        return GetStorageRoots()

    # directive: auto-handoff | # see transcode.ST9
    def _QueueNextStage(self, MediaFileId: int, LabelThatRan: str) -> Optional[Dict[str, Any]]:
        """Queue the stage the file's bucket names; never the label that just ran."""
        from Features.TranscodeJob import ProcessingModeMetadata
        from Features.TranscodeQueue.QueueManagementBusinessService import QueueManagementBusinessService
        Rows = self.DatabaseManager.DatabaseService.ExecuteQuery(
            "SELECT WorkBucket FROM MediaFiles WHERE Id = %s", (int(MediaFileId),)
        )
        if not Rows:
            raise RuntimeError(f"Hand-off: MediaFiles row {MediaFileId} not found after placement")
        Bucket = Rows[0]['WorkBucket']
        Stale = self.DatabaseManager.DatabaseService.ExecuteNonQuery(
            "DELETE FROM TranscodeQueue WHERE MediaFileId = %s AND Status = 'Pending' "
            "AND ProcessingMode = %s AND TestVariantSetId IS NULL",
            (int(MediaFileId), LabelThatRan),
        )
        if Stale:
            LoggingService.LogWarning(
                f"Hand-off: removed {Stale} pending {LabelThatRan} row(s) for MediaFileId={MediaFileId}; that stage just placed its output",
                "TranscodedOutputPlacement", "_QueueNextStage"
            )
        if not ProcessingModeMetadata.IsKnown(Bucket):
            return None
        if Bucket == LabelThatRan:
            LoggingService.LogError(
                f"Hand-off: MediaFileId={MediaFileId} is still in bucket {Bucket} after a {LabelThatRan} job placed its output; not queued again",
                "TranscodedOutputPlacement", "_QueueNextStage"
            )
            return None
        Result = QueueManagementBusinessService().AddJobToQueue(MediaFileId=MediaFileId, ProcessingMode=Bucket)
        if Result.get('Success'):
            Verb = "already pending" if Result.get('AlreadyQueued') else "queued"
            LoggingService.LogInfo(
                f"Hand-off: MediaFileId={MediaFileId} {LabelThatRan} -> {Bucket} {Verb} (row {Result.get('ItemId')})",
                "TranscodedOutputPlacement", "_QueueNextStage"
            )
        else:
            LoggingService.LogError(
                f"Hand-off: MediaFileId={MediaFileId} {LabelThatRan} -> {Bucket} not queued: {Result.get('ErrorMessage')}",
                "TranscodedOutputPlacement", "_QueueNextStage"
            )
        return Result

    # directive: auto-handoff | # see transcode.ST9 | see transcoded-output-placement.C4 | see transcoded-output-placement.C13
    def Execute(self, OriginalFilePath: str, TranscodedFilePath: str, NetworkOriginalPath: str = None,
                FFmpegCommand: Optional[str] = None, SourceMediaFileId: Optional[int] = None,
                Mode: str = 'Transcode') -> Dict[str, Any]:
        """Rename .ip -> final, refresh MediaFiles, delete original; see transcoded-output-placement.C4."""
        try:
            LocalOriginalPath = Path.FromLegacyString(OriginalFilePath, self._GetStorageRoots()).Resolve(self._GetWorker())
            LocalStagedPath = Path.FromLegacyString(TranscodedFilePath, self._GetStorageRoots()).Resolve(self._GetWorker())

            LoggingService.LogFunctionEntry("Execute", "TranscodedOutputPlacement",
                                          LocalOriginalPath, LocalStagedPath)

            StepsCompleted = []

            if not LocalExists(LocalStagedPath):  # allow: local-path; host-resolved
                ErrorMsg = f"Staged file not found: {LocalStagedPath}"
                LoggingService.LogError(ErrorMsg, "TranscodedOutputPlacement", "Execute")
                return {'Success': False, 'ErrorMessage': ErrorMsg}

            if not LocalStagedPath.endswith('.ip'):
                ErrorMsg = (
                    f"Staged file does not end in .ip: {LocalStagedPath}. "
                    f"The .ip pattern is the only supported producer for FileReplacement."
                )
                LoggingService.LogError(ErrorMsg, "TranscodedOutputPlacement", "Execute")
                return {'Success': False, 'ErrorMessage': ErrorMsg}

            TargetPath = LocalStagedPath[:-len('.ip')]

            SameSlotReplacement = LocalSamePath(TargetPath, LocalOriginalPath)

            if LocalExists(TargetPath) and not SameSlotReplacement:
                ErrorMsg = (
                    f"Refusing to overwrite existing file at target: {TargetPath}. "
                    f"A prior replacement may have partially succeeded and left this artifact behind."
                )
                LoggingService.LogError(ErrorMsg, "TranscodedOutputPlacement", "Execute")
                return {'Success': False, 'ErrorMessage': ErrorMsg}

            BackupPath = LocalOriginalPath + '.bak' if SameSlotReplacement else None
            if SameSlotReplacement and LocalExists(BackupPath):
                try:
                    os.remove(BackupPath)
                    LoggingService.LogInfo(
                        f"Removed pre-existing backup before same-slot replacement: {BackupPath}",
                        "TranscodedOutputPlacement", "Execute"
                    )
                except Exception as PreBakEx:
                    ErrorMsg = (
                        f"Same-slot replacement: pre-existing backup {BackupPath} could not be cleared: {str(PreBakEx)}. "
                        f"Refusing to proceed."
                    )
                    LoggingService.LogError(ErrorMsg, "TranscodedOutputPlacement", "Execute")
                    return {'Success': False, 'ErrorMessage': ErrorMsg}

            PlacedLoudness = None
            if PlanFactory().FromProcessingMode(Mode).AudioOp == 'Reencode':  # see audio-normalization.C44
                PlacedLoudness, MeasureReason = EbuR128MeasurementService().MeasureLoudness(LocalStagedPath)
                if PlacedLoudness is None:
                    ErrorMsg = f"Loudness measurement of staged output {LocalStagedPath} failed: {MeasureReason}"
                    LoggingService.LogError(ErrorMsg, "TranscodedOutputPlacement", "Execute")
                    return {'Success': False, 'ErrorMessage': ErrorMsg}

            Renamer = FilesystemRenameWithBackup(LocalStagedPath, TargetPath, BackupPath)  # see transcoded-output-placement.C13
            try:
                Renamer.Apply()
                StepsCompleted.append(f"Renamed {LocalBasename(LocalStagedPath)} -> {LocalBasename(TargetPath)}")
                LoggingService.LogInfo(
                    f"Dropped .ip suffix: {LocalStagedPath} -> {TargetPath}",
                    "TranscodedOutputPlacement", "Execute"
                )
            except Exception as RenameEx:
                Renamer.Rollback()
                ErrorMsg = f"Failed to rename .ip to final target: {str(RenameEx)}"
                LoggingService.LogError(ErrorMsg, "TranscodedOutputPlacement", "Execute")
                return {'Success': False, 'ErrorMessage': ErrorMsg}

            try:
                TargetSize = LocalGetSize(TargetPath)
                if TargetSize <= 0:
                    LoggingService.LogWarning(
                        f"Target file is empty after rename (size={TargetSize}): {TargetPath}",
                        "TranscodedOutputPlacement", "Execute"
                    )
                else:
                    StepsCompleted.append(f"Verified target file has {TargetSize} bytes")
            except Exception as e:
                LoggingService.LogWarning(
                    f"Could not stat target after rename ({TargetPath}): {str(e)}",
                    "TranscodedOutputPlacement", "Execute"
                )

            CanonicalOriginal = NetworkOriginalPath or OriginalFilePath
            # canonical dirname (ntpath) + worker-local TargetPath basename (LocalBasename)
            CanonicalNewPath = ntpath.join(ntpath.dirname(CanonicalOriginal), LocalBasename(TargetPath))
            UpdateResult = self._UpdateMediaFilesAfterReplacement(CanonicalOriginal, CanonicalNewPath,
                                                                   FFmpegCommand=FFmpegCommand,
                                                                   Mode=Mode)
            HandoffMediaFileId = None
            if UpdateResult.get('Success', False):
                StepsCompleted.append("Updated MediaFiles table")
                Renamer.Commit()  # see transcoded-output-placement.C13
                if SameSlotReplacement and BackupPath:
                    StepsCompleted.append(f"Removed backup {LocalBasename(BackupPath)}")
                RecomputeMediaFileId = UpdateResult.get('MediaFileId')
                if RecomputeMediaFileId:
                    if PlacedLoudness is not None:  # see audio-normalization.C44
                        if EbuR128MeasurementService().PersistLoudness(RecomputeMediaFileId, PlacedLoudness):
                            StepsCompleted.append(f"Recorded placed-file loudness {PlacedLoudness.IntegratedLufs} LUFS")
                        else:
                            LoggingService.LogError(f"Placed-file loudness not recorded for MediaFileId={RecomputeMediaFileId}; compliance reads the pre-encode measurement", "TranscodedOutputPlacement", "Execute")
                    try:
                        from Features.AudioNormalization.Services.AudioStateService import AudioStateService
                        if AudioStateService.DetectNormalizationInCommand(FFmpegCommand):
                            if AudioStateService.MarkAudioComplete(RecomputeMediaFileId):
                                StepsCompleted.append("Marked AudioComplete=true (post-normalize)")
                    except Exception as AudioEx:
                        LoggingService.LogException(
                            f"MarkAudioComplete failed for MediaFileId={RecomputeMediaFileId} -- "
                            f"replacement still succeeded; next admin recompute will reconcile",
                            AudioEx, "TranscodedOutputPlacement", "Execute"
                        )
                    # directive: dialog-boost-marker-unify | # see dialog-boost-marker-unify.C4
                    from Core.Database.DatabaseService import DatabaseService as _DbSvc
                    _DbSvc().ExecuteNonQuery(
                        "UPDATE MediaFiles SET HasDialogBoostTrack = HasDialogBoostTrack IS TRUE OR COALESCE(("
                        "  SELECT DialogBoostEmitted FROM TranscodeAttempts "
                        "  WHERE MediaFileId = %s AND Success IS NOT FALSE "
                        "  ORDER BY Id DESC LIMIT 1"
                        "), FALSE) WHERE Id = %s",
                        (RecomputeMediaFileId, RecomputeMediaFileId),
                    )
                    StepsCompleted.append("Updated HasDialogBoostTrack from the placing attempt")
                    try:
                        from Features.TranscodeQueue.QueueManagementBusinessService import QueueManagementBusinessService
                        Updated = QueueManagementBusinessService().RecomputeForFiles([RecomputeMediaFileId])
                        StepsCompleted.append(f"Recomputed compliance (updated {Updated} row)")
                        HandoffMediaFileId = RecomputeMediaFileId
                    except Exception as RecomputeEx:
                        LoggingService.LogException(
                            f"RecomputeForFiles failed for MediaFileId={RecomputeMediaFileId} after replacement",
                            RecomputeEx, "TranscodedOutputPlacement", "Execute"
                        )
            else:
                # BUG-0067 rollback (see transcoded-output-placement.C13 / S4): no orphan on disk, no silent Success=True.
                UpdateError = UpdateResult.get('ErrorMessage', 'Unknown update error')
                LoggingService.LogError(
                    f"MediaFiles update failed after rename to {TargetPath}; rolling back filesystem. Update error: {UpdateError}",
                    "TranscodedOutputPlacement", "Execute"
                )
                Renamer.Rollback()  # see transcoded-output-placement.C13
                if SameSlotReplacement and LocalExists(LocalStagedPath):  # allow: local-path; host-resolved
                    try:
                        os.remove(LocalStagedPath)
                    except Exception as CleanEx:
                        LoggingService.LogException(
                            f"Rollback: could not remove staging artifact {LocalStagedPath}",
                            CleanEx, "TranscodedOutputPlacement", "Execute"
                        )
                LoggingService.LogInfo(
                    f"Rollback after MediaFiles update failure completed via FilesystemRenameWithBackup",
                    "TranscodedOutputPlacement", "Execute"
                )
                return {
                    'Success': False,
                    'ErrorMessage': f'MediaFiles update failed: {UpdateError}',
                    'StepsCompleted': StepsCompleted,
                    'RollbackErrors': None,
                }

            if LocalSamePath(LocalOriginalPath, TargetPath):
                StepsCompleted.append("Original and target are the same path; no original to delete")
            elif LocalExists(LocalOriginalPath):
                try:
                    os.remove(LocalOriginalPath)
                    StepsCompleted.append(f"Deleted original {LocalBasename(LocalOriginalPath)}")
                    LoggingService.LogInfo(f"Deleted original source file: {LocalOriginalPath}",
                                         "TranscodedOutputPlacement", "Execute")
                except Exception as e:
                    LoggingService.LogWarning(
                        f"Could not delete original source (left at {LocalOriginalPath}): {str(e)}",
                        "TranscodedOutputPlacement", "Execute"
                    )
            else:
                StepsCompleted.append("Original source was already absent")

            if HandoffMediaFileId:
                try:
                    Handoff = self._QueueNextStage(HandoffMediaFileId, Mode)
                    if Handoff and Handoff.get('Success'):
                        StepsCompleted.append("Queued next stage")
                # fail-loud-ok: output is placed and the original is gone; a hand-off error is logged and the file stays in its bucket
                except Exception as HandoffEx:
                    LoggingService.LogException(
                        f"Hand-off failed for MediaFileId={HandoffMediaFileId} after {Mode} placement",
                        HandoffEx, "TranscodedOutputPlacement", "Execute"
                    )

            return {
                'Success': True,
                'StepsCompleted': StepsCompleted,
                'Message': f'File replacement completed successfully. Steps: {", ".join(StepsCompleted)}',
                'CanonicalOriginalPath': CanonicalOriginal,
                'CanonicalNewPath': CanonicalNewPath,
            }

        except Exception as e:
            LoggingService.LogException(f"Exception in complete file replacement process", e,
                                      "TranscodedOutputPlacement", "Execute")
            return {
                'Success': False,
                'ErrorMessage': f'Exception during file replacement: {str(e)}'
            }

    # directive: filereplacement-decompose | see worker-lifecycle.C12
    def FinalizePartialReplacement(self, OriginalLocalPath: str, FinalLocalPath: str,
                                    CanonicalOriginalPath: str) -> Dict[str, Any]:
        """Crash-recovery: complete a replacement past the rename but before original delete; see worker-lifecycle.C12."""
        try:
            StepsCompleted = []
            if not LocalExists(FinalLocalPath):
                return {'Success': False, 'ErrorMessage': f'Final file does not exist: {FinalLocalPath}'}

            # canonical dirname (ntpath) + worker-local FinalLocalPath basename (LocalBasename)
            CanonicalNewPath = ntpath.join(ntpath.dirname(CanonicalOriginalPath), LocalBasename(FinalLocalPath))
            UpdateResult = self._UpdateMediaFilesAfterReplacement(CanonicalOriginalPath, CanonicalNewPath)
            if UpdateResult.get('Success', False):
                StepsCompleted.append("Updated MediaFiles table")
            else:
                # BUG-0067 (see transcoded-output-placement.C13): crash-recovery must not mask a failed update as success.
                UpdateError = UpdateResult.get('ErrorMessage', 'Unknown update error')
                LoggingService.LogError(
                    f"FinalizePartialReplacement: MediaFiles update failed for {FinalLocalPath}. Error: {UpdateError}",
                    "TranscodedOutputPlacement", "FinalizePartialReplacement"
                )
                return {
                    'Success': False,
                    'ErrorMessage': f'MediaFiles update failed during crash recovery: {UpdateError}',
                    'StepsCompleted': StepsCompleted,
                }

            if LocalSamePath(OriginalLocalPath, FinalLocalPath):
                StepsCompleted.append("Original and final are the same path; no delete needed")
            elif LocalExists(OriginalLocalPath):
                try:
                    os.remove(OriginalLocalPath)
                    StepsCompleted.append(f"Deleted original {LocalBasename(OriginalLocalPath)}")
                    LoggingService.LogInfo(f"FinalizePartialReplacement: deleted original {OriginalLocalPath}",
                                         "TranscodedOutputPlacement", "FinalizePartialReplacement")
                except Exception as e:
                    LoggingService.LogWarning(
                        f"FinalizePartialReplacement: could not delete original (left at {OriginalLocalPath}): {str(e)}",
                        "TranscodedOutputPlacement", "FinalizePartialReplacement"
                    )
            else:
                StepsCompleted.append("Original already absent")

            try:  # see jellyfin-push-notify.C1
                from Services.JellyfinNotifyService import NotifyReplaced
                NotifyReplaced(CanonicalOriginalPath, CanonicalNewPath, self.DatabaseManager.DatabaseService)
            except Exception as NfEx:
                LoggingService.LogException(
                    "Jellyfin notify swallowed at FinalizePartialReplacement boundary",
                    NfEx, "TranscodedOutputPlacement", "FinalizePartialReplacement",
                )

            return {'Success': True, 'StepsCompleted': StepsCompleted}
        except Exception as e:
            LoggingService.LogException(
                f"FinalizePartialReplacement failed for {OriginalLocalPath} -> {FinalLocalPath}",
                e, "TranscodedOutputPlacement", "FinalizePartialReplacement"
            )
            return {'Success': False, 'ErrorMessage': str(e)}

    # directive: filereplacement-decompose | see remuxed-flag.C4, transcoded-output-placement
    def _UpdateMediaFilesAfterReplacement(self, OriginalFilePath: str, NewFilePath: str,
                                          FFmpegCommand: Optional[str] = None,
                                          Mode: str = 'Transcode') -> Dict[str, Any]:
        """Re-probe + update MediaFiles row; see remuxed-flag.C4."""
        try:
            LoggingService.LogFunctionEntry("_UpdateMediaFilesAfterReplacement", "TranscodedOutputPlacement",
                                          OriginalFilePath, NewFilePath)

            media_file = self.DatabaseManager.GetMediaFileByPath(OriginalFilePath)
            if not media_file:
                return {
                    'Success': False,
                    'ErrorMessage': f'MediaFile record not found for path: {OriginalFilePath}'
                }

            LocalNewFilePath = Path.FromLegacyString(NewFilePath, self._GetStorageRoots()).Resolve(self._GetWorker())
            metadata = self.FileManager.ExtractMediaMetadata(LocalNewFilePath)
            if not metadata.get('Success', False):
                OriginalError = metadata.get('ErrorMessage', 'Unknown error')
                LoggingService.LogError(
                    f"Re-probe failed for transcoded file at '{LocalNewFilePath}' (canonical: '{NewFilePath}'): {OriginalError}",
                    "TranscodedOutputPlacement", "_UpdateMediaFilesAfterReplacement"
                )
                return {
                    'Success': False,
                    'ErrorMessage': OriginalError,
                    'LocalNewFilePath': LocalNewFilePath,
                    'CanonicalNewFilePath': NewFilePath,
                }

            # directive: path-schema-migration | # see path.S8
            _P = Path.FromLegacyString(NewFilePath, self._GetStorageRoots())
            media_file.StorageRootId = _P.StorageRootId
            media_file.RelativePath = _P.RelativePath
            media_file.FileName = ntpath.basename(NewFilePath)  # canonical display (Windows shape)

            media_file.SizeMB = metadata.get('FileSizeMB', media_file.SizeMB)
            media_file.VideoBitrateKbps = metadata.get('VideoBitrateKbps')
            media_file.AudioBitrateKbps = metadata.get('AudioBitrateKbps')
            media_file.Resolution = metadata.get('Resolution')
            media_file.Codec = metadata.get('VideoCodec')
            media_file.DurationMinutes = metadata.get('DurationMinutes')
            media_file.FrameRate = metadata.get('FrameRate')

            media_file.TotalFrames = metadata.get('TotalFrames')
            media_file.CodecProfile = metadata.get('CodecProfile')
            media_file.ColorRange = metadata.get('ColorRange')
            media_file.FieldOrder = metadata.get('FieldOrder')
            media_file.HasBFrames = metadata.get('HasBFrames')
            media_file.RefFrames = metadata.get('RefFrames')
            media_file.PixelFormat = metadata.get('PixelFormat')
            media_file.Level = metadata.get('Level')
            media_file.AudioChannels = metadata.get('AudioChannels')
            media_file.AudioSampleRate = metadata.get('AudioSampleRate')
            media_file.AudioSampleFormat = metadata.get('AudioSampleFormat')
            media_file.AudioChannelLayout = metadata.get('AudioChannelLayout')
            media_file.AudioCodec = metadata.get('AudioCodec')
            media_file.SubtitleFormats = metadata.get('SubtitleFormats')
            media_file.ContainerFormat = metadata.get('ContainerFormat')
            media_file.OverallBitrate = metadata.get('OverallBitrate')
            media_file.AudioLanguages = metadata.get('AudioLanguages')
            media_file.HasExplicitEnglishAudio = metadata.get('HasExplicitEnglishAudio')

            NewResolution = media_file.Resolution or ''
            if NewResolution and 'x' in NewResolution:
                try:
                    Parts = NewResolution.split('x', 1)
                    Width = int(Parts[0])
                    Height = int(Parts[1])
                    if Width >= 3000:
                        media_file.ResolutionCategory = "2160p"
                    elif Width >= 1700:
                        media_file.ResolutionCategory = "1080p"
                    elif Width >= 1100:
                        media_file.ResolutionCategory = "720p"
                    elif Width >= 600:
                        media_file.ResolutionCategory = "480p"
                    elif Height >= 2000:
                        media_file.ResolutionCategory = "2160p"
                    elif Height >= 950:
                        media_file.ResolutionCategory = "1080p"
                    elif Height >= 650:
                        media_file.ResolutionCategory = "720p"
                    else:
                        media_file.ResolutionCategory = "480p"
                except (ValueError, IndexError):
                    pass

            self._PostFlightRegistry.Get(Mode).Execute(media_file, 0, NewFilePath)  # see remuxed-flag.C4

            NewFieldOrder = (metadata.get('FieldOrder') or '').strip().lower()
            if NewFieldOrder:
                media_file.IsInterlaced = '0' if NewFieldOrder == 'progressive' else '1'

            if FFmpegCommand:
                try:
                    from Features.AudioNormalization.Services.AudioStateService import AudioStateService
                    DerivedMode = AudioStateService.DetectNormalizationMode(FFmpegCommand)
                    if DerivedMode is not None:
                        media_file.AudioNormalizationMode = DerivedMode
                except Exception as ModeEx:
                    LoggingService.LogException(
                        f"Failed to derive AudioNormalizationMode from command",
                        ModeEx, "TranscodedOutputPlacement", "_UpdateMediaFilesAfterReplacement",
                    )

            try:
                NewMtime = datetime.fromtimestamp(
                    LocalGetMTime(LocalNewFilePath), tz=timezone.utc
                ).replace(tzinfo=None)
                media_file.FileModificationTime = NewMtime
                media_file.LastModifiedDate = NewMtime
                media_file.FileSize = LocalGetSize(LocalNewFilePath)
            except Exception as e:
                LoggingService.LogException(
                    f"Failed to re-stamp filesystem timestamps from {LocalNewFilePath}",
                    e, "TranscodedOutputPlacement", "_UpdateMediaFilesAfterReplacement"
                )

            media_file.LastScannedDate = datetime.now(timezone.utc)

            # directive: orphan-generators-stop -- reparent FK children to surviving row BEFORE delete. Stale scan-artifact rows may hold TranscodeAttempts / TranscodeFiles; FK rule SET NULL fails against NOT NULL constraint, aborts DELETE, leaves original orphaned.
            self.DatabaseManager.DatabaseService.ExecuteNonQuery(
                "UPDATE TranscodeAttempts SET MediaFileId = %s "
                "WHERE MediaFileId IN ("
                "  SELECT Id FROM MediaFiles "
                "  WHERE StorageRootId = %s AND LOWER(RelativePath) = LOWER(%s) AND Id <> %s"
                ")",
                (media_file.Id, media_file.StorageRootId, media_file.RelativePath, media_file.Id),
            )
            self.DatabaseManager.DatabaseService.ExecuteNonQuery(
                "UPDATE TranscodeFiles SET MediaFileId = %s "
                "WHERE MediaFileId IN ("
                "  SELECT Id FROM MediaFiles "
                "  WHERE StorageRootId = %s AND LOWER(RelativePath) = LOWER(%s) AND Id <> %s"
                ")",
                (media_file.Id, media_file.StorageRootId, media_file.RelativePath, media_file.Id),
            )
            self.DatabaseManager.DatabaseService.ExecuteNonQuery(
                "DELETE FROM MediaFiles WHERE StorageRootId = %s AND LOWER(RelativePath) = LOWER(%s) AND Id <> %s",
                (media_file.StorageRootId, media_file.RelativePath, media_file.Id),
            )

            self.DatabaseManager.SaveMediaFile(media_file)

            try:
                self.DatabaseManager.DatabaseService.ExecuteNonQuery(
                    "UPDATE MediaFiles SET NeedsReprobe = FALSE WHERE Id = %s AND NeedsReprobe = TRUE",
                    (media_file.Id,),
                )
            except Exception as ReprobeEx:
                LoggingService.LogException(
                    f"Failed to clear NeedsReprobe after replacement for MediaFileId={media_file.Id}",
                    ReprobeEx, "TranscodedOutputPlacement", "_UpdateMediaFilesAfterReplacement",
                )

            LoggingService.LogInfo(f"Successfully updated MediaFiles record for: {OriginalFilePath}",
                                 "TranscodedOutputPlacement", "_UpdateMediaFilesAfterReplacement")

            return {
                'Success': True,
                'Message': 'MediaFiles table updated successfully',
                'MediaFileId': media_file.Id,
            }

        except Exception as e:
            LoggingService.LogException(f"Exception updating MediaFiles after replacement", e,
                                      "TranscodedOutputPlacement", "_UpdateMediaFilesAfterReplacement")
            return {
                'Success': False,
                'ErrorMessage': f'Exception updating MediaFiles: {str(e)}'
            }

