import re


_TAIL_MARKER = 'FFmpeg output tail:'
_ERROR_HINTS = ('error', 'failed', 'invalid', 'not found', 'unsupported', 'not supported',
                'cannot', 'could not', 'no such', 'too long', 'denied', 'impossible')
_PROGRESS_RX = re.compile(r'^\s*(frame=|size=|video:|\[out#)', re.IGNORECASE)
_CONTEXT_PREFIX_RX = re.compile(r'^(\s*\[[^\]]*\]\s*)+')
_EXIT_DUMP_RX = re.compile(r'(\(exit -?\d+\)):.*$')


# see recent-transcodes.S2
def _Headline(FirstLine: str) -> str:
    Head = FirstLine.split(_TAIL_MARKER)[0].strip()
    return _EXIT_DUMP_RX.sub(r'\1', Head).rstrip(' :')


# see recent-transcodes.S2
def _FirstErrorLine(Lines) -> str:
    for Line in Lines:
        if _PROGRESS_RX.match(Line):
            continue
        Clean = _CONTEXT_PREFIX_RX.sub('', Line).strip()
        if Clean and any(H in Clean.lower() for H in _ERROR_HINTS):
            return Clean
    return ''


# see recent-transcodes.S2
def SummarizeFailure(Message: str) -> str:
    Lines = Message.strip().splitlines()
    if not Lines:
        return ''
    Headline = _Headline(Lines[0])
    Rest = Lines[1:]
    if _TAIL_MARKER in Lines[0]:
        Rest = [Lines[0].split(_TAIL_MARKER, 1)[1]] + Rest
    Detail = _FirstErrorLine(Rest)
    if Detail and Detail.lower() not in Headline.lower():
        return f"{Headline} -- {Detail}"
    return Headline
