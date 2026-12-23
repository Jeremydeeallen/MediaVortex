from Features.RecentTranscodes.FailureReason import SummarizeFailure


def test_ffmpeg_tail_reduced_to_headline_plus_first_error():
    Msg = ("Transcode failed: Transcoding failed with return code 222 FFmpeg output tail: frame= 96 fps=0.0\n"
           "frame= 4819 fps=332 q=148.0 size=   43776KiB time=00:02:40.66\n"
           "[sost#0:3/mov_text @ 0x636e] [enc:mov_text @ 0x636e] Subtitle encoding failed\n"
           "[sost#0:3/mov_text @ 0x636e] [enc:mov_text @ 0x636e] Error encoding a frame: Numerical result out of range\n")
    assert SummarizeFailure(Msg) == ("Transcode failed: Transcoding failed with return code 222 "
                                     "-- Subtitle encoding failed")


def test_version_banner_noise_dropped_from_headline():
    Msg = ("Exception during AudioFix: stereo downmix failed (exit 183): 2.102 / 62. 12.102\n"
           "  libavdevice    62.  3.102 / 62.  3.102\n"
           "[in#0 @ 0x6036e7cf5400] moov atom not found\n"
           "Error opening input files: Invalid data found when processing input\n")
    assert SummarizeFailure(Msg) == ("Exception during AudioFix: stereo downmix failed (exit 183) "
                                     "-- moov atom not found")


def test_short_message_returned_unchanged():
    assert SummarizeFailure("AudioFix produced no Dialog Boost track") == "AudioFix produced no Dialog Boost track"


def test_detail_already_in_headline_not_repeated():
    Msg = "AudioFix failed: Transcoding failed with return code 1 FFmpeg output tail: The command line is too long."
    assert SummarizeFailure(Msg) == ("AudioFix failed: Transcoding failed with return code 1 "
                                     "-- The command line is too long.")
