"""Package each rater's files (their blank CSV, item evidence, instructions) into handoff/H1_rater_N.zip."""
import hashlib
import json
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main():
    out = HERE / 'handoff'
    out.mkdir(exist_ok=True)
    hashes = {}
    for n in (1, 2):
        path = out / f'H1_rater_{n}.zip'
        with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
            z.write(HERE / f'rater_{n}' / f'ANSWER_RATINGS_H1_rater_{n}.csv', f'ANSWER_RATINGS_H1_rater_{n}.csv')
            z.write(HERE / 'ITEM_EVIDENCE.md', 'ITEM_EVIDENCE.md')
            z.write(HERE / 'RATER_INSTRUCTIONS.md', 'RATER_INSTRUCTIONS.md')
        hashes[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    print(json.dumps(hashes, indent=1))


if __name__ == '__main__':
    main()
