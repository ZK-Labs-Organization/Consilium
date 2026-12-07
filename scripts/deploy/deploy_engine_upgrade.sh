#!/usr/bin/env bash
set -euo pipefail

echo "[1/3] build backend"
mvn clean package -DskipTests

echo "[2/3] train model"
python scripts/ml/train_model.py

echo "[3/3] start app"
java -jar target/award-log-1.0-SNAPSHOT.jar
