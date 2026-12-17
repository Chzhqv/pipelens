"""The TypeScript compiler as a resolver: which project function does each call mean.

`run_checker` starts the Node script in this folder (`check.cjs`, TypeScript 6.0.3 from this folder's own
`node_modules`) and reads its answer; `apply_answers` adds the answers to parsed call sites.
"""

from pipelens.importer.languages.typescript.checker.apply import Applied, apply_answers
from pipelens.importer.languages.typescript.checker.runner import (
    CHECKER_DIR,
    CheckedCall,
    CheckerResult,
    CheckerTarget,
    run_checker,
)

__all__ = [
    "Applied", "CHECKER_DIR", "CheckedCall", "CheckerResult", "CheckerTarget", "apply_answers", "run_checker",
]
