# see policy.W4, policy.C6 -- the one editor of EncoderSettings rows: GET lists every (Encoder, QualityTier) row, PUT writes whole rows; GET /Tiers lists the ladder tiers for every tier picker
from typing import Any, Dict, List, Optional

from flask import Blueprint, jsonify, request

from Core.Logging.LoggingService import LoggingService
from Features.Policy.EncoderSettingsRepository import EncoderSettingsRepository
from Features.Policy.LibraryPolicyRepository import LibraryPolicyRepository
from Features.Policy.TierLadderRepository import TierLadderRepository

RATE_CONTROLS = ('vbr', 'icq', 'cq', 'crf')
TEXT_COLUMNS = ('Preset', 'Tune', 'Multipass', 'RateControl', 'PixelFormat', 'BRefMode')
INT_COLUMNS = ('SpatialAq', 'TemporalAq', 'Gop', 'RcLookahead', 'BFrames', 'QsvExtBrc', 'QsvAdaptiveI', 'QsvAdaptiveB',
               'QsvLookAheadDepth', 'QsvBStrategy', 'QsvTileCols', 'QsvTileRows', 'Quality', 'FilmGrain')
FLOAT_COLUMNS = ('MaxRateMultiplier', 'BufSizeMultiplier')
EDITABLE_COLUMNS = TEXT_COLUMNS + INT_COLUMNS + FLOAT_COLUMNS
KEY_COLUMNS = ('Encoder', 'QualityTier')


# see policy.W4 -- the GUI says Quality; the column is Crf (the encoder's own quality index: crf / cq / icq)
class RowCoercionError(ValueError):
    pass


# see policy.W4
def _Coerce(Row: Dict[str, Any]) -> Dict[str, Any]:
    Unknown = sorted(set(Row) - set(EDITABLE_COLUMNS) - set(KEY_COLUMNS))
    if Unknown:
        raise RowCoercionError(f"unknown column(s) {Unknown}")
    Changes: Dict[str, Any] = {}
    for Name in EDITABLE_COLUMNS:
        if Name not in Row:
            continue
        Value = Row[Name]
        if Value is None or (isinstance(Value, str) and Value.strip() == ''):
            Changes[Name] = None
            continue
        try:
            if Name in INT_COLUMNS:
                Changes[Name] = int(Value)
            elif Name in FLOAT_COLUMNS:
                Changes[Name] = float(Value)
            else:
                Changes[Name] = str(Value).strip()
        except (TypeError, ValueError):
            raise RowCoercionError(f"{Name} must be a number (got {Value!r})")
    if 'RateControl' in Changes:
        if Changes['RateControl'] is None or Changes['RateControl'].lower() not in RATE_CONTROLS:
            raise RowCoercionError(f"RateControl must be one of {RATE_CONTROLS} (got {Changes['RateControl']!r})")
        Changes['RateControl'] = Changes['RateControl'].lower()
    if 'Quality' in Changes:
        Changes['Crf'] = Changes.pop('Quality')
    return Changes


# see policy.W4
def _RowToJson(Settings) -> Dict[str, Any]:
    Json = {Name: getattr(Settings, Name) for Name in KEY_COLUMNS + TEXT_COLUMNS + FLOAT_COLUMNS}
    for Name in INT_COLUMNS:
        Json[Name] = getattr(Settings, 'Crf') if Name == 'Quality' else getattr(Settings, Name)
    return Json


# see policy.W4
class EncoderSettingsController:

    # see policy.W4
    def __init__(self, Repository: Optional[EncoderSettingsRepository] = None, Ladder: Optional[TierLadderRepository] = None,
                 Libraries: Optional[LibraryPolicyRepository] = None):
        self.Blueprint = Blueprint('policy_encoder_settings', __name__, url_prefix='/api/Policy')
        self.Repository = Repository or EncoderSettingsRepository()
        self.Ladder = Ladder or TierLadderRepository()
        self.Libraries = Libraries or LibraryPolicyRepository()
        self._RegisterRoutes()

    # see policy.W4
    def _RegisterRoutes(self):
        @self.Blueprint.route('/EncoderSettings', methods=['GET'])
        # see policy.W4
        def list_encoder_settings():
            try:
                Rows = [_RowToJson(S) for S in self.Repository.ListAll()]
                return jsonify({'Success': True, 'Message': 'OK', 'Data': {'Rows': Rows, 'RateControls': list(RATE_CONTROLS), 'Columns': list(EDITABLE_COLUMNS)}})
            except Exception as Ex:  # fail-loud-ok: HTTP boundary, returns Success=False with the error
                LoggingService.LogException("list_encoder_settings failed", Ex, "EncoderSettingsController", "list_encoder_settings")
                return jsonify({'Success': False, 'Message': str(Ex), 'Data': {}}), 500

        @self.Blueprint.route('/EncoderSettings', methods=['PUT'])
        # see policy.W4 -- whole rows by (Encoder, QualityTier); the next encode reads them, nothing to recompute
        def update_encoder_settings():
            try:
                Body = request.get_json(force=True, silent=True) or {}
                Rows: List[Dict[str, Any]] = Body.get('Rows') or []
                if not isinstance(Rows, list) or not Rows:
                    return jsonify({'Success': False, 'Message': 'Rows (non-empty list) required', 'Data': {}}), 400
                Prepared = []
                for Row in Rows:
                    Encoder = Row.get('Encoder')
                    Tier = Row.get('QualityTier')
                    if not Encoder or not isinstance(Tier, int):
                        return jsonify({'Success': False, 'Message': f"Each row needs Encoder and integer QualityTier (got {Row!r})", 'Data': {}}), 400
                    try:
                        Prepared.append((Encoder, Tier, _Coerce(Row)))
                    except RowCoercionError as Ex:
                        return jsonify({'Success': False, 'Message': f"{Encoder} tier {Tier}: {Ex}", 'Data': {}}), 400
                Updated = 0
                for Encoder, Tier, Changes in Prepared:
                    Updated += self.Repository.Update(Encoder, Tier, Changes)
                return jsonify({'Success': True, 'Message': f'{Updated} encoder row(s) saved', 'Data': {'Updated': Updated}})
            except ValueError as Ex:
                return jsonify({'Success': False, 'Message': str(Ex), 'Data': {}}), 400
            except Exception as Ex:  # fail-loud-ok: HTTP boundary, returns Success=False with the error
                LoggingService.LogException("update_encoder_settings failed", Ex, "EncoderSettingsController", "update_encoder_settings")
                return jsonify({'Success': False, 'Message': str(Ex), 'Data': {}}), 500

        @self.Blueprint.route('/Tiers', methods=['GET'])
        # see policy.W2 -- every tier picker (bulk queue, files view, library default) lists the ladder's tiers from Profiles, never a literal 1-5
        def list_tiers():
            try:
                Tiers = self.Ladder.ListTierProfiles()
                Libraries = {str(L.StorageRootId): L.DefaultQualityTier for L in self.Libraries.ListLibraries()}
                return jsonify({'Success': True, 'Message': 'OK', 'Data': {'Tiers': Tiers, 'LibraryDefaults': Libraries}})
            except Exception as Ex:  # fail-loud-ok: HTTP boundary, returns Success=False with the error
                LoggingService.LogException("list_tiers failed", Ex, "EncoderSettingsController", "list_tiers")
                return jsonify({'Success': False, 'Message': str(Ex), 'Data': {}}), 500
