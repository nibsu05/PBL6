"""Check the frozen daily models with the versioned live Vrain reader."""

from src.gfs_window import BASE, PUBLIC, ROOT, assert_dependencies, read_json, sha


SOURCE_RELEASE = PUBLIC / 'live_source_v2.json'
LIVE_READER = 'src/gfs_window_live.py'


def check_live_freeze():
    freeze = read_json(BASE / 'model_freeze.json')
    training = BASE / 'training_lock.json'
    if sha(training) != freeze['training_lock_sha256']:
        raise ValueError('Training lock changed')
    lock = read_json(training)
    release = read_json(SOURCE_RELEASE)
    if release['original_live_reader_sha256'] != lock['code'][LIVE_READER]:
        raise ValueError('Live source release does not match the training bundle')
    live_code = {**lock['code'], LIVE_READER: release['reader_sha256']}
    assert_dependencies({**lock, 'code': live_code})
    for files in (release['reader_dependencies'], freeze['artifacts']):
        for rel, digest in files.items():
            if sha(ROOT / rel) != digest:
                raise ValueError('Frozen live dependency changed: ' + rel)
    return sha(SOURCE_RELEASE)
