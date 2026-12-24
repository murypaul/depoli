"""python -m depoli.compiler"""
import os
import subprocess
import sys

from depoli.noyau import BIBLIOTHEQUE, SOURCES

OPTIONS = ['-O3', '-fno-math-errno', '-ffp-contract=off', '-fopenmp', '-shared', '-fPIC', '-Wall', '-Werror']


def compiler(sortie=BIBLIOTHEQUE):
    # un nom par processus : sous un nom commun, une compilation écrirait dans la bibliothèque qu'une autre vient de
    # mettre en place, peut-être déjà chargée
    provisoire = sortie.with_suffix(f'.{os.getpid()}.tmp')
    try:
        subprocess.run(['gcc', *OPTIONS, '-o', str(provisoire), *map(str, SOURCES), '-lm'], check=True)
        provisoire.replace(sortie)
    finally:
        provisoire.unlink(missing_ok=True)
    return sortie


if __name__ == '__main__':
    try:
        print(compiler())
    except (OSError, subprocess.CalledProcessError) as e:
        sys.exit(f'Compilation impossible (gcc) : {e}')
