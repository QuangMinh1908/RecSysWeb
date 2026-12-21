# -*- coding: utf-8 -*-
"""Run the packaged example request through AB5_lightgbm."""

import json
import os

from predictor import AB5Predictor

here = os.path.dirname(os.path.abspath(__file__))
req = json.load(open(os.path.join(here, "example_request.json"), encoding="utf-8"))
model = AB5Predictor(here)
print(json.dumps(model.predict(req), ensure_ascii=False, indent=2))
