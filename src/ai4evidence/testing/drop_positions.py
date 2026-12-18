# SPDX-License-Identifier: EUPL-1.2
"""Fields-stage test double: the real fields stage, then `issuing_authority` loses its page regions.

Used to show that an element without provenance rejects the output (reference case C):
`AI4E_TEST_HOOKS=1 AI4E_STAGE_OVERRIDE_FIELDS=ai4evidence.testing.drop_positions:stage`.
"""

from typing import Any

from ai4evidence.stagekit import Context
from ai4evidence.stages import fields as fields_stage

FIELD = "issuing_authority"


def stage(ctx: Context) -> dict[str, Any]:
    out = fields_stage.run(ctx)
    for f in out["fields"]:
        if f["name"] == FIELD:
            f["provenance"]["regions"] = []
    return out
