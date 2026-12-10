import pytest

from cueready.filenames import ascii_fallback, build_filename, clean_title
from cueready.presets import PRESETS, ConvertOptions, OptionsError, validate


def test_presets_match_the_brief():
    assert PRESETS["qlab"]["options"] == ConvertOptions("wav", 48000, "24", "stereo")
    assert PRESETS["protools"]["options"].format == "wav"
    assert PRESETS["protools"]["options"].sample_rate == 48000
    assert PRESETS["protools"]["options"].bit_depth == "24"
    assert PRESETS["standard_wav"]["options"] == ConvertOptions("wav", 44100, "16", "original")
    assert PRESETS["mp3_320"]["options"].bitrate_kbps == 320
    assert PRESETS["original"]["options"].format == "original"
    # QLab and Pro Tools must not be duplicates.
    assert PRESETS["qlab"]["options"] != PRESETS["protools"]["options"]


def test_preset_with_override():
    o = validate({"preset": "qlab", "sample_rate": 96000})
    assert (o.format, o.sample_rate, o.bit_depth) == ("wav", 96000, "24")


@pytest.mark.parametrize("raw, msg", [
    ({"format": "exe"}, "Unsupported format"),
    ({"format": "flac", "bit_depth": "32f"}, "cannot store"),
    ({"format": "mp3", "bit_depth": "24", "sample_rate": None}, "bit depth does not apply"),
    ({"format": "mp3", "sample_rate": 96000, "bit_depth": None}, "at most 48 kHz"),
    ({"format": "wav", "sample_rate": 22050}, "Unsupported sample rate"),
    ({"format": "wav", "bitrate_kbps": 320}, "no bitrate"),
    ({"format": "original", "sample_rate": 48000, "bit_depth": None, "channels": "original"}, "no other settings"),
    ({"preset": "nope"}, "Unknown preset"),
    ({"format": "wav", "channels": "7.1"}, "channel mode"),
    ({"format": "wav; rm -rf /"}, "Unsupported format"),
])
def test_invalid_combinations_are_rejected(raw, msg):
    with pytest.raises(OptionsError, match=msg):
        validate(raw)


def test_original_sample_rate_strings():
    assert validate({"format": "wav", "sample_rate": "original", "bit_depth": "24"}).sample_rate is None
    assert validate({"format": "m4a", "sample_rate": "", "bit_depth": "", "bitrate_kbps": 256}).bitrate_kbps == 256


@pytest.mark.parametrize("title, artist, expected", [
    ("Never Gonna Give You Up (Official Music Video)", "Rick Astley", "Rick Astley - Never Gonna Give You Up.wav"),
    ("Queen - Bohemian Rhapsody [Official Video Remastered]", "Queen Official", "Queen - Bohemian Rhapsody.wav"),
    ("Clair de Lune (HD)", "Some Pianist - Topic", "Some Pianist - Clair de Lune.wav"),
    ('Bad/Name: "x"?*', None, "BadName x.wav"),
    ("", "", "audio.wav"),
    ("...hidden", None, "hidden.wav"),
    ("Café del Mar (Lyrics)", "Énergie", "Énergie - Café del Mar.wav"),
])
def test_build_filename(title, artist, expected):
    assert build_filename(title, artist, "wav") == expected


def test_clean_title_and_length():
    assert clean_title("Song [Official Audio]") == "Song"
    assert len(build_filename("x" * 500, None, "wav")) <= 124
    assert ascii_fallback("Énergie - Café.wav") == "Energie - Cafe.wav"
