#!/bin/bash
pkill -f "uvicorn.*api.main" && echo "Model service stopped" || echo "No process found"
