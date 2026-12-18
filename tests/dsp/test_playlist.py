import itertools
from hashlib import file_digest

import soundfile as sf
from relay.audio import RATE
from relay.audio.fixtures import CATALOG, DEMO_ORDER, create


def test_awkward_playlist_has_distinct_stereo_songs(tmp_path):
    assert sorted(DEMO_ORDER) == list(range(len(CATALOG)))
    hashes = set()
    tempos = []
    for i in DEMO_ORDER:
        path = tmp_path / f"{i}.wav"
        create(path, i)
        info = sf.info(path)
        assert info.channels == 2 and info.samplerate == RATE and info.duration >= 40
        with path.open("rb") as f:
            hashes.add(file_digest(f, "sha256").hexdigest())
        tempos.append(CATALOG[i].bpm)
    assert len(hashes) == 5
    assert all(abs(a - b) > 10 for a, b in itertools.pairwise(tempos))
