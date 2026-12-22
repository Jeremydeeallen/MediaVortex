from flask import Blueprint, jsonify, render_template, request

from Core.Logging.LoggingService import LoggingService
from Features.WorkBucket.Domain.BucketKey import BucketKey
from Features.WorkBucket.Domain.FileListRequest import FileListRequest
from Features.WorkBucket.Domain.ListSeriesRequest import ListSeriesRequest
from Features.WorkBucket.Domain.ProfileName import InvalidProfileError
from Features.WorkBucket.Domain.SeriesIdentity import SeriesIdentity
from Features.WorkBucket.Repositories.FilesByBitrateRepository import FilesByBitrateRepository
from Features.WorkBucket.Repositories.FilesInSeriesRepository import FilesInSeriesRepository
from Features.WorkBucket.Repositories.SeriesQueryRepository import SeriesQueryRepository
from Features.WorkBucket.Services.QueueAdmissionAppService import QueueAdmissionAppService
from Features.WorkBucket.Services.SeriesProfileService import SeriesProfileService


# directive: work-transcode-unified | # see work-bucket.C1
class WorkBucketController:
    """Flask blueprint serving /Work/<bucket> + /api/Work/<bucket>/*. HTTP-only -- no SQL, no business logic."""

    # directive: work-transcode-unified | # see work-bucket.C1
    def __init__(self):
        self.Blueprint = Blueprint('work_bucket', __name__)
        self.SeriesRepo = SeriesQueryRepository()
        self.FilesRepo = FilesInSeriesRepository()
        self.FilesByBitrateRepo = FilesByBitrateRepository()
        self.ProfileService = SeriesProfileService()
        self.QueueService = QueueAdmissionAppService()
        self._RegisterRoutes()

    # directive: work-transcode-unified | # see work-bucket.C1
    def _RegisterRoutes(self):
        @self.Blueprint.route('/Work/<url_key>', methods=['GET'])
        # directive: work-transcode-unified | # see work-bucket.C1
        def render_page(url_key):
            Bucket = BucketKey.FromUrlKey(url_key)
            if Bucket is None:
                return render_template('Error.html', ErrorCode=404, ErrorMessage=f"Unknown work bucket: {url_key}"), 404
            return render_template('WorkBucket.html', UrlKey=url_key, Bucket=Bucket)

        @self.Blueprint.route('/api/Work/<url_key>', methods=['GET'])
        # directive: work-transcode-unified | # see work-bucket.C2
        def list_series(url_key):
            try:
                Bucket = BucketKey.FromUrlKey(url_key)
                if Bucket is None:
                    return jsonify({'Success': False, 'Message': f"Unknown bucket: {url_key}", 'Data': {}}), 404
                Req = ListSeriesRequest.FromQueryArgs(request.args)
                Result = self.SeriesRepo.ListSeriesByBucket(
                    Bucket=Bucket,
                    Query=Req.PagedQuery,
                    Sort=Req.Sort,
                    Filter=Req.Filter,
                )
                return jsonify({
                    'Success': True, 'Message': 'OK',
                    'Data': {
                        'Bucket': Bucket.BucketName,
                        'Total': Result.TotalCount,
                        'Page': Result.Page,
                        'PageSize': Result.PageSize,
                        'Series': [S.ToJson() for S in Result.Rows],
                    },
                })
            except Exception as Ex:
                LoggingService.LogException(f"list_series failed for {url_key}", Ex, "WorkBucketController", "list_series")
                return jsonify({'Success': False, 'Message': str(Ex), 'Data': {}}), 500

        @self.Blueprint.route('/api/Work/<url_key>/Series/<path:sid>', methods=['GET'])
        # directive: work-transcode-unified | # see work-bucket.C2
        def list_files_in_series(url_key, sid):
            try:
                Bucket = BucketKey.FromUrlKey(url_key)
                if Bucket is None:
                    return jsonify({'Success': False, 'Message': f"Unknown bucket: {url_key}", 'Data': {}}), 404
                Identity = SeriesIdentity.FromCompositeKey(sid)
                Files = self.FilesRepo.ListFilesInSeries(Identity, Bucket)
                return jsonify({
                    'Success': True, 'Message': 'OK',
                    'Data': {
                        'Bucket': Bucket.BucketName,
                        'Series': Identity.ToCompositeKey(),
                        'Files': [F.ToJson() for F in Files],
                    },
                })
            except ValueError as Ex:
                return jsonify({'Success': False, 'Message': str(Ex), 'Data': {}}), 400
            except Exception as Ex:
                LoggingService.LogException(f"list_files_in_series failed for {url_key}/{sid}", Ex, "WorkBucketController", "list_files_in_series")
                return jsonify({'Success': False, 'Message': str(Ex), 'Data': {}}), 500

        @self.Blueprint.route('/api/Work/<url_key>/Series/<path:sid>/Profile', methods=['POST'])
        # directive: work-transcode-unified | # see work-bucket.C3
        def set_series_profile(url_key, sid):
            try:
                Bucket = BucketKey.FromUrlKey(url_key)
                if Bucket is None:
                    return jsonify({'Success': False, 'Message': f"Unknown bucket: {url_key}", 'Data': {}}), 404
                Identity = SeriesIdentity.FromCompositeKey(sid)
                Body = request.get_json(force=True, silent=True) or {}
                RawName = Body.get('ProfileName', '')
                Affected = self.ProfileService.SetProfile(Identity, RawName)
                return jsonify({
                    'Success': True, 'Message': f"Applied profile to {Affected} files",
                    'Data': {'FilesAffected': Affected, 'ProfileName': RawName},
                })
            except InvalidProfileError as Ex:
                return jsonify({'Success': False, 'Message': str(Ex), 'Data': {}}), 400
            except ValueError as Ex:
                return jsonify({'Success': False, 'Message': str(Ex), 'Data': {}}), 400
            except Exception as Ex:
                LoggingService.LogException(f"set_series_profile failed for {url_key}/{sid}", Ex, "WorkBucketController", "set_series_profile")
                return jsonify({'Success': False, 'Message': str(Ex), 'Data': {}}), 500

        @self.Blueprint.route('/api/Work/<url_key>/Series/<path:sid>/Profile', methods=['DELETE'])
        # directive: work-transcode-unified | # see work-bucket.C3
        def clear_series_profile(url_key, sid):
            try:
                Bucket = BucketKey.FromUrlKey(url_key)
                if Bucket is None:
                    return jsonify({'Success': False, 'Message': f"Unknown bucket: {url_key}", 'Data': {}}), 404
                Identity = SeriesIdentity.FromCompositeKey(sid)
                self.ProfileService.ClearProfile(Identity)
                return jsonify({'Success': True, 'Message': 'Profile cleared', 'Data': {}})
            except ValueError as Ex:
                return jsonify({'Success': False, 'Message': str(Ex), 'Data': {}}), 400
            except Exception as Ex:
                LoggingService.LogException(f"clear_series_profile failed for {url_key}/{sid}", Ex, "WorkBucketController", "clear_series_profile")
                return jsonify({'Success': False, 'Message': str(Ex), 'Data': {}}), 500

        @self.Blueprint.route('/api/Work/<url_key>/Series/<path:sid>/Queue', methods=['POST'])
        # directive: work-transcode-unified | # see work-bucket.C4
        def queue_series(url_key, sid):
            try:
                Bucket = BucketKey.FromUrlKey(url_key)
                if Bucket is None:
                    return jsonify({'Success': False, 'Message': f"Unknown bucket: {url_key}", 'Data': {}}), 404
                Identity = SeriesIdentity.FromCompositeKey(sid)
                Result = self.QueueService.AdmitSeries(Identity, Bucket)
                return jsonify({
                    'Success': True,
                    'Message': f"Queued {Result.Inserted} (already-queued {Result.AlreadyQueued}, already-transcoded/skipped {Result.Skipped}, deferred {Result.AdmissionDeferred}, errored {Result.Errored}) of {Result.Total}",
                    'Data': {
                        'Inserted': Result.Inserted,
                        'AlreadyQueued': Result.AlreadyQueued,
                        'Skipped': Result.Skipped,
                        'AdmissionDeferred': Result.AdmissionDeferred,
                        'Errored': Result.Errored,
                        'Total': Result.Total,
                    },
                })
            except ValueError as Ex:
                return jsonify({'Success': False, 'Message': str(Ex), 'Data': {}}), 400
            except Exception as Ex:
                LoggingService.LogException(f"queue_series failed for {url_key}/{sid}", Ex, "WorkBucketController", "queue_series")
                return jsonify({'Success': False, 'Message': str(Ex), 'Data': {}}), 500

        @self.Blueprint.route('/api/Work/<url_key>/Queue/<int:media_file_id>', methods=['POST'])
        # directive: transcode-flow-canonical | # see transcode-flow-canonical.C25
        def queue_one(url_key, media_file_id):
            try:
                Bucket = BucketKey.FromUrlKey(url_key)
                if Bucket is None:
                    return jsonify({'Success': False, 'Message': f"Unknown bucket: {url_key}", 'Data': {}}), 404
                QualityLabel = request.args.get('quality') or None
                QualityTierRaw = request.args.get('tier')
                QualityTier = None
                if QualityTierRaw is not None and QualityTierRaw != '':
                    try:
                        QualityTier = int(QualityTierRaw)
                    except (TypeError, ValueError):
                        return jsonify({'Success': False, 'Message': f"tier query param must be an integer; got {QualityTierRaw!r}", 'Data': {}}), 400
                R = self.QueueService.AdmitOne(media_file_id, Bucket, QualityLabel=QualityLabel, QualityTier=QualityTier)
                MessageByStatus = {
                    'queued': 'Queued',
                    'already_queued': 'Already queued',
                    'skipped': 'Skipped (quality already acceptable)',
                    'error': 'Admission failed',
                }
                return jsonify({
                    'Success': R.Status != 'error',
                    'Message': MessageByStatus.get(R.Status, R.Status),
                    'Data': {'Status': R.Status, 'QueueId': R.QueueId, 'ProcessingMode': Bucket.ProcessingMode},
                })
            except Exception as Ex:
                LoggingService.LogException(f"queue_one failed for {url_key}/{media_file_id}", Ex, "WorkBucketController", "queue_one")
                return jsonify({'Success': False, 'Message': str(Ex), 'Data': {}}), 500

        @self.Blueprint.route('/api/Work/<url_key>/Files', methods=['GET'])
        # see work-bucket.W9, work-bucket.C12
        def list_files(url_key):
            try:
                Bucket = BucketKey.FromUrlKey(url_key)
                if Bucket is None:
                    return jsonify({'Success': False, 'Message': f"Unknown bucket: {url_key}", 'Data': {}}), 404
                try:
                    Req = FileListRequest.FromQueryArgs(request.args)
                except ValueError as Ex:
                    return jsonify({'Success': False, 'Message': str(Ex), 'Data': {}}), 400
                Result = self.FilesByBitrateRepo.List(Bucket, Req.Filter, Req.ResolutionCategory, Req.MinKbps, Req.PagedQuery)
                return jsonify({
                    'Success': True, 'Message': 'OK',
                    'Data': {
                        'Bucket': Bucket.BucketName,
                        'Total': Result.TotalCount,
                        'Page': Result.Page,
                        'PageSize': Result.PageSize,
                        'Files': [F.ToJson() for F in Result.Rows],
                    },
                })
            except Exception as Ex:
                LoggingService.LogException(f"list_files failed for {url_key}", Ex, "WorkBucketController", "list_files")
                return jsonify({'Success': False, 'Message': str(Ex), 'Data': {}}), 500

        @self.Blueprint.route('/api/Work/<url_key>/QueueFiles', methods=['POST'])
        # see work-bucket.W10, work-bucket.C13
        def queue_files(url_key):
            try:
                Bucket = BucketKey.FromUrlKey(url_key)
                if Bucket is None:
                    return jsonify({'Success': False, 'Message': f"Unknown bucket: {url_key}", 'Data': {}}), 404
                if not Bucket.AllowsBulkQueue:
                    return jsonify({'Success': False, 'Message': f"Bucket {url_key} does not support queue-selected", 'Data': {}}), 400
                Body = request.get_json(force=True, silent=True) or {}
                RawIds = Body.get('MediaFileIds')
                if not isinstance(RawIds, list) or not RawIds:
                    return jsonify({'Success': False, 'Message': 'MediaFileIds (non-empty list of int) required', 'Data': {}}), 400
                if len(RawIds) > 500:
                    return jsonify({'Success': False, 'Message': f"At most 500 MediaFileIds per call (got {len(RawIds)})", 'Data': {}}), 400
                if not all(isinstance(I, int) and not isinstance(I, bool) for I in RawIds):
                    return jsonify({'Success': False, 'Message': 'MediaFileIds must all be integers', 'Data': {}}), 400
                QualityTier = Body.get('QualityTier')
                if QualityTier is not None and QualityTier != '':
                    try:
                        QualityTier = int(QualityTier)
                    except (TypeError, ValueError):
                        return jsonify({'Success': False, 'Message': f"QualityTier must be int; got {QualityTier!r}", 'Data': {}}), 400
                else:
                    QualityTier = None
                Result = self.QueueService.AdmitMany(Bucket, RawIds, QualityTier=QualityTier)
                return jsonify({
                    'Success': True,
                    'Message': f"Queued {Result.Inserted} (already {Result.AlreadyQueued}, skipped {Result.Skipped}, deferred {Result.AdmissionDeferred}, errored {Result.Errored}) of {Result.Total}",
                    'Data': {
                        'Inserted': Result.Inserted,
                        'AlreadyQueued': Result.AlreadyQueued,
                        'Skipped': Result.Skipped,
                        'AdmissionDeferred': Result.AdmissionDeferred,
                        'Errored': Result.Errored,
                        'Total': Result.Total,
                    },
                })
            except Exception as Ex:
                LoggingService.LogException(f"queue_files failed for {url_key}", Ex, "WorkBucketController", "queue_files")
                return jsonify({'Success': False, 'Message': str(Ex), 'Data': {}}), 500

        @self.Blueprint.route('/api/Profiles/Active', methods=['GET'])
        # directive: work-transcode-unified | # see work-bucket.C3
        def list_active_profiles():
            try:
                from Core.Database.DatabaseService import DatabaseService
                Rows = DatabaseService().ExecuteQuery(
                    "SELECT ProfileName FROM Profiles "
                    "WHERE Draft = FALSE AND Active = TRUE "
                    "ORDER BY SortOrder NULLS LAST, ProfileName"
                )
                Profiles = [{'ProfileName': R['profilename']} for R in (Rows or [])]
                return jsonify({'Success': True, 'Message': 'OK', 'Data': {'Profiles': Profiles}})
            except Exception as Ex:
                LoggingService.LogException("list_active_profiles failed", Ex, "WorkBucketController", "list_active_profiles")
                return jsonify({'Success': False, 'Message': str(Ex), 'Data': {}}), 500

        @self.Blueprint.route('/api/Work/<url_key>/BulkQueue', methods=['POST'])
        # directive: work-bucket-bulk-queue | # see work-bucket.C11
        def bulk_queue(url_key):
            try:
                Bucket = BucketKey.FromUrlKey(url_key)
                if Bucket is None:
                    return jsonify({'Success': False, 'Message': f"Unknown bucket: {url_key}", 'Data': {}}), 404
                if not Bucket.AllowsBulkQueue:
                    return jsonify({'Success': False, 'Message': f"Bucket {url_key} does not support bulk-queue", 'Data': {}}), 400
                Body = request.get_json(force=True, silent=True) or {}
                try:
                    StorageRootId = int(Body.get('StorageRootId'))
                except (TypeError, ValueError):
                    return jsonify({'Success': False, 'Message': 'StorageRootId (int) required', 'Data': {}}), 400
                QualityTier = Body.get('QualityTier')
                if QualityTier is not None and QualityTier != '':
                    try:
                        QualityTier = int(QualityTier)
                    except (TypeError, ValueError):
                        return jsonify({'Success': False, 'Message': f"QualityTier must be int; got {QualityTier!r}", 'Data': {}}), 400
                else:
                    QualityTier = None
                Result = self.QueueService.AdmitBulk(Bucket, StorageRootId, QualityTier=QualityTier)
                return jsonify({
                    'Success': True,
                    'Message': f"Queued {Result.Inserted} (already {Result.AlreadyQueued}, skipped {Result.Skipped}, deferred {Result.AdmissionDeferred}, errored {Result.Errored}) of {Result.Total}",
                    'Data': {
                        'Inserted': Result.Inserted,
                        'AlreadyQueued': Result.AlreadyQueued,
                        'Skipped': Result.Skipped,
                        'AdmissionDeferred': Result.AdmissionDeferred,
                        'Errored': Result.Errored,
                        'Total': Result.Total,
                    },
                })
            except Exception as Ex:
                LoggingService.LogException(f"bulk_queue failed for {url_key}", Ex, "WorkBucketController", "bulk_queue")
                return jsonify({'Success': False, 'Message': str(Ex), 'Data': {}}), 500

        @self.Blueprint.route('/api/StorageRoots', methods=['GET'])
        # directive: work-bucket-bulk-queue | # see work-bucket.C6
        def list_storage_roots():
            try:
                from Core.Database.DatabaseService import DatabaseService
                Rows = DatabaseService().ExecuteQuery(
                    "SELECT Id, Name, CanonicalPrefix FROM StorageRoots ORDER BY Id"
                )
                Roots = [{'Id': int(R['id']), 'Name': R['name'], 'CanonicalPrefix': R['canonicalprefix']} for R in (Rows or [])]
                return jsonify({'Success': True, 'Message': 'OK', 'Data': {'StorageRoots': Roots}})
            except Exception as Ex:
                LoggingService.LogException("list_storage_roots failed", Ex, "WorkBucketController", "list_storage_roots")
                return jsonify({'Success': False, 'Message': str(Ex), 'Data': {}}), 500
