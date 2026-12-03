#!/usr/bin/env python3
import argparse
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument('source',type=Path)
root=p.parse_args().source.resolve()
launcher=root/'crates/horizon-client/src/android/launcher.rs'
pages=root/'crates/horizon-client/src/android/launcher_pages.rs'
print('launcher sources found:',launcher.is_file(),pages.is_file())
