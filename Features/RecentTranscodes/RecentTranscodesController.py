from flask import Blueprint, jsonify, render_template, request

from Features.RecentTranscodes.RecentTranscodesRepository import RecentTranscodesRepository


RecentTranscodesBlueprint = Blueprint('RecentTranscodes', __name__)

_MAX_LIMIT = 200


# see recent-transcodes.W1
@RecentTranscodesBlueprint.route('/History', methods=['GET'])
def RecentTranscodesPage():
    return render_template('History.html')


# see recent-transcodes.W1
@RecentTranscodesBlueprint.route('/api/RecentTranscodes', methods=['GET'])
def GetRecentTranscodes():
    try:
        SuccessLimit = int(request.args.get('successLimit', 25))
        FailureLimit = int(request.args.get('failureLimit', 10))
    except ValueError:
        return jsonify({'Success': False, 'Message': 'successLimit and failureLimit must be integers', 'Data': {}}), 400
    if not (1 <= SuccessLimit <= _MAX_LIMIT and 1 <= FailureLimit <= _MAX_LIMIT):
        return jsonify({'Success': False, 'Message': f'limits must be between 1 and {_MAX_LIMIT}', 'Data': {}}), 400
    Repo = RecentTranscodesRepository()
    return jsonify({
        'Success': True,
        'Message': '',
        'Data': {
            'Blocked': Repo.GetBlockedFiles(_MAX_LIMIT),
            'BlockedTotal': Repo.CountBlocked(),
            'Failures': Repo.GetRecentFailures(FailureLimit),
            'Successes': Repo.GetRecentSuccesses(SuccessLimit),
        },
    }), 200
