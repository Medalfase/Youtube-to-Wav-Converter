"""Conversion engine tests. Every output is checked with the independent
inspector (stdlib header parser + libsndfile), not with FFmpeg's own report."""
import numpy as np
import pytest
import soundfile as sf

from cueready import audio
from cueready.presets import validate
from verify_audio import inspect


def convert(src, tmp_path, **raw):
    info = audio.probe(src)
    opts = validate(raw)
    peak = audio.measure_peak_db(src) if audio.needs_peak_check(info, opts) else None
    plan = audio.plan_conversion(src, info, opts, tmp_path / "out", {"title": "T", "artist": "A"}, source_peak_db=peak)
    seen = []
    audio.run_ffmpeg(plan.args, info.duration, seen.append)
    out = tmp_path / f"out.{plan.extension}"
    assert out.exists() and seen[-1] == 1.0
    return out, plan


def test_qlab_preset_from_cd_quality(media, tmp_path):
    out, plan = convert(media["wav16"], tmp_path, preset="qlab")
    i = inspect(out)
    assert (i["container"], i["encoding"], i["sample_rate"], i["bits"], i["channels"]) == ("RIFF", "pcm", 48000, 24, 2)
    assert abs(i["duration"] - 3.0) < 0.01
    assert abs(i["dominant_hz"] - 1000) < 2             # content preserved through resampling
    assert -19 < i["peak_dbfs"] < -17                   # 1/8 full scale sine = -18.06 dBFS, level unchanged
    assert any("Upsampled from 44.1 kHz to 48 kHz" in n for n in plan.notes)
    assert any("still that of the 16-bit source" in n for n in plan.notes)


def test_qlab_from_opus_keeps_48k_and_flags_lossy(media, tmp_path):
    out, plan = convert(media["webm"], tmp_path, preset="qlab")
    i = inspect(out)
    assert (i["sample_rate"], i["bits"], i["channels"]) == (48000, 24, 2)
    assert any("Source is lossy (OPUS" in n for n in plan.notes)
    assert not any("Upsampled" in n for n in plan.notes)


def test_protools_keeps_mono(media, tmp_path):
    out, _ = convert(media["flac96"], tmp_path, preset="protools")
    i = inspect(out)
    assert (i["sample_rate"], i["bits"], i["channels"]) == (48000, 24, 1)
    assert abs(i["dominant_hz"] - 440) < 2


def test_standard_wav_dithers_to_16(media, tmp_path):
    out, plan = convert(media["flac96"], tmp_path, preset="standard_wav")
    i = inspect(out)
    assert (i["sample_rate"], i["bits"], i["encoding"]) == (44100, 16, "pcm")
    assert any("TPDF dither" in n for n in plan.notes)


def test_dither_is_really_applied(media, tmp_path):
    """A -100 dBFS tone is below 16-bit resolution: plain truncation gives a
    DC-ish -1/0 pattern, TPDF dither gives symmetric noise around zero."""
    out, _ = convert(media["tiny24"], tmp_path, format="wav", sample_rate=48000, bit_depth="16", channels="original")
    x, _ = sf.read(out, dtype="int16")
    assert x.min() < 0 < x.max()
    assert abs(float(x.mean())) < 0.2


def test_16bit_source_to_16bit_is_bit_exact(media, tmp_path):
    out, plan = convert(media["wav16"], tmp_path, format="wav", sample_rate=44100, bit_depth="16", channels="original")
    a, _ = sf.read(media["wav16"], dtype="int16")
    b, _ = sf.read(out, dtype="int16")
    assert np.array_equal(a, b)
    assert not any("dither" in n for n in plan.notes)


@pytest.mark.parametrize("fmt, depth, enc, bits", [
    ("wav", "32f", "float", 32), ("aiff", "24", "pcm", 24), ("aiff", "32f", "float", 32), ("aiff", "16", "pcm", 16),
])
def test_wav_aiff_depths(media, tmp_path, fmt, depth, enc, bits):
    out, _ = convert(media["wavf32"], tmp_path, format=fmt, sample_rate=96000, bit_depth=depth, channels="stereo")
    i = inspect(out)
    assert (i["encoding"], i["bits"], i["sample_rate"], i["channels"]) == (enc, bits, 96000, 2)
    assert abs(i["duration"] - 2.0) < 0.01


def test_flac_24(media, tmp_path):
    out, _ = convert(media["wavf32"], tmp_path, format="flac", sample_rate=None, bit_depth="24", channels="original")
    with sf.SoundFile(out) as f:
        assert (f.samplerate, f.channels, f.subtype) == (48000, 2, "PCM_24")


def test_mp3_320_and_rate_cap(media, tmp_path):
    out, plan = convert(media["flac96"], tmp_path, preset="mp3_320")
    d = audio.describe_output(out)
    assert d["codec"] == "mp3" and d["sample_rate"] == 48000
    assert 300_000 <= d["bit_rate"] <= 330_000
    assert any("at most 48 kHz" in n for n in plan.notes)


def test_m4a(media, tmp_path):
    out, _ = convert(media["wav16"], tmp_path, format="m4a", sample_rate=48000, channels="mono", bitrate_kbps=256)
    d = audio.describe_output(out)
    assert (d["codec"], d["sample_rate"], d["channels"]) == ("aac", 48000, 1)


def test_original_copies_opus_untouched(media, tmp_path):
    out, plan = convert(media["webm"], tmp_path, preset="original")
    assert plan.extension == "opus"
    assert "-c:a" in plan.args and plan.args[plan.args.index("-c:a") + 1] == "copy"
    d = audio.describe_output(out)
    assert d["codec"] == "opus"


def test_original_ac3_falls_back_to_flac(media, tmp_path):
    out, plan = convert(media["ac3"], tmp_path, preset="original")
    assert plan.extension == "flac"
    assert audio.describe_output(out)["channels"] == 6


def test_video_extraction(media, tmp_path):
    info = audio.probe(media["mp4"])
    assert info.has_video
    out, _ = convert(media["mp4"], tmp_path, preset="qlab")
    d = audio.describe_output(out)
    assert d["codec"] == "pcm_s24le" and d["sample_rate"] == 48000


def test_mono_to_stereo_full_level_and_stereo_to_mono_average(media, tmp_path):
    out, _ = convert(media["flac96"], tmp_path, format="wav", sample_rate=96000, bit_depth="24", channels="stereo")
    x, _ = sf.read(out)
    assert x.shape[1] == 2 and np.allclose(np.abs(x).max(axis=0), 0.125, atol=1e-3)   # no -3 dB drop
    (tmp_path / "m").mkdir()
    out2, _ = convert(media["wav16"], tmp_path / "m", format="wav", sample_rate=44100, bit_depth="24", channels="mono")
    y, _ = sf.read(out2)
    assert y.ndim == 1 and abs(np.abs(y).max() - 0.125) < 1e-3


def test_cover_art_and_tags(media, tmp_path):
    info = audio.probe(media["mp3cover"])
    assert info.has_cover and not info.has_video
    assert info.tags["artist"] == "Band"
    assert audio.extract_cover(media["mp3cover"], tmp_path / "a.jpg")


def test_metadata_is_written(media, tmp_path):
    out, _ = convert(media["wav16"], tmp_path, preset="qlab")
    tags = audio.probe(out).tags
    assert tags.get("title") == "T" and tags.get("artist") == "A"


def test_playlist_and_non_media_are_refused(media):
    with pytest.raises(audio.ProbeError):
        audio.probe(media["evil"])
    with pytest.raises(audio.ProbeError, match="Playlist"):
        audio.probe(media["hls"])
    with pytest.raises(audio.ProbeError):
        audio.probe(media["text"])


def test_no_shell_and_static_filters(media, tmp_path):
    """User text (title) goes only into a single -metadata argv entry."""
    info = audio.probe(media["wav16"])
    plan = audio.plan_conversion(media["wav16"], info, validate({"preset": "qlab"}), tmp_path / "o",
                                 {"title": "x'; -f null /dev/null; aresample=1", "artist": None})
    af = plan.args[plan.args.index("-af") + 1]
    assert "x'" not in af
    assert "title=x'; -f null /dev/null; aresample=1" in plan.args


# ----------------------------------------------------------------- review regressions

def test_hot_float_source_is_not_clipped(media, tmp_path):
    """A float source peaking at +4.9 dBFS must not be hard-clipped into 24-bit."""
    out, plan = convert(media["hot_float"], tmp_path, preset="qlab")
    x, _ = sf.read(out)
    peak_db = 20 * np.log10(np.abs(x).max())
    assert -0.2 < peak_db <= -0.09
    assert np.count_nonzero(np.abs(x) > 0.9999) == 0            # no flat-topped samples
    assert any("above full scale" in n and "lowered by" in n for n in plan.notes)


def test_hot_float_kept_in_32f(media, tmp_path):
    out, plan = convert(media["hot_float"], tmp_path, format="wav", sample_rate=None, bit_depth="32f", channels="original")
    x, _ = sf.read(out)
    assert 20 * np.log10(np.abs(x).max()) > 1.5          # fixture peaks at +1.85 dBFS; level kept
    assert not any("lowered" in n for n in plan.notes)


def test_hot_opus_not_clipped(media, tmp_path):
    out, plan = convert(media["hot_opus"], tmp_path, preset="qlab")
    x, _ = sf.read(out)
    assert np.abs(x).max() < 0.9999 and any("lowered by" in n for n in plan.notes)


def test_normal_level_source_unchanged(media, tmp_path):
    out, plan = convert(media["webm"], tmp_path, preset="qlab")
    assert not any("lowered" in n for n in plan.notes)


def test_16bit_stereo_to_mono_is_really_dithered(media, tmp_path):
    out, plan = convert(media["wav16"], tmp_path, format="wav", sample_rate=44100, bit_depth="16", channels="mono")
    assert any("TPDF" in n for n in plan.notes)
    plan_af = plan.args[plan.args.index("-af") + 1]
    assert plan_af.startswith("aformat=sample_fmts=flt,pan=mono")


def test_mp3_odd_rates_and_surround(media, tmp_path):
    out, plan = convert(media["rate22k"], tmp_path, preset="mp3_320")
    d = audio.describe_output(out)
    assert d["sample_rate"] == 44100 and d["bit_rate"] >= 300_000
    (tmp_path / "b").mkdir()
    out, plan = convert(media["rate37k"], tmp_path / "b", preset="mp3_320")
    assert audio.describe_output(out)["sample_rate"] == 44100
    (tmp_path / "c").mkdir()
    out, plan = convert(media["ac3"], tmp_path / "c", preset="mp3_320")
    assert audio.describe_output(out)["channels"] == 2
    assert any("MP3 holds at most 2 channels" in n for n in plan.notes)


def test_aiff_over_4gb_refused(media, tmp_path):
    info = audio.probe(media["wavf32"])
    info.duration = 200 * 60   # 200 min of 96k/32f stereo ≈ 9 GB
    with pytest.raises(audio.ConvertError, match="4 GB"):
        audio.plan_conversion(media["wavf32"], info, validate({"format": "aiff", "sample_rate": 96000,
                              "bit_depth": "32f", "channels": "stereo"}), tmp_path / "o")


def test_original_8bit_aiff_and_float_label(media, tmp_path):
    out, plan = convert(media["aiff8"], tmp_path, preset="original")
    assert plan.extension == "aiff" and out.exists()
    (tmp_path / "f").mkdir()
    _, plan = convert(media["wavf32"], tmp_path / "f", preset="original")
    assert any("32-bit float" in n for n in plan.notes) and not any("32f-bit" in n for n in plan.notes)
