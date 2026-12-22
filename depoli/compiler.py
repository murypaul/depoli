"""python -m depoli.compiler"""
import subprocess
import sys

from depoli.noyau import BIBLIOTHEQUE, SOURCES

OPTIONS = ['-O3', '-fno-math-errno', '-ffp-contract=off', '-fopenmp', '-shared', '-fPIC', '-Wall', '-Werror']


def compiler(sortie=BIBLIOTHEQUE):
    provisoire = sortie.with_suffix('.tmp')
    subprocess.run(['gcc', *OPTIONS, '-o', str(provisoire), *map(str, SOURCES), '-lm'], check=True)
    provisoire.replace(sortie)
    return sortie


if __name__ == '__main__':
    try:
        print(compiler())
    except (OSError, subprocess.CalledProcessError) as e:
        sys.exit(f'Compilation impossible (gcc) : {e}')
