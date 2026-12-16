# Paper sources

From the repository root, use the committed evidence to regenerate the
tables and figures and build the paper.

```sh
export PYTHONPATH=src
python3 -m study.analyze
python3 -m study.audit --receipts
python3 -m study.efficiency
python3 -m study.native --summarize
python3 -m study.behavior --summarize
python3 -m study.order --summarize
python3 -m study.figures
python3 paper/build.py
```

The [study guide](../study/README.md) covers original input and inference
replay. The source archive is flat and self-contained. Its main file is
`main.tex`, using the standard article class. Equations, drawings, tables
and the bibliography are LaTeX source. No external graphics, shell escape,
BibTeX, network or inference are required to compile it.

The release was built with pdfTeX 1.40.29 in TeX Live 2026. Run
`python3 paper/build.py --verify` to check byte reproducibility under the
same toolchain. Different TeX releases can change line breaking, font
subsets and PDF metadata. The normal build checks archive members, compiles
from extracted source three times and rejects overfull boxes and unresolved
references. Inspect all pages after changes.

The article omits an author line. Set the appropriate title-page attribution
and submission metadata before any external submission. No submission is
performed by these scripts.
