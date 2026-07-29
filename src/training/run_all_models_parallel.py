"""
Inventra AI — Step 6d: Launch XGBoost + Prophet + DeepAR on SageMaker in parallel.

How it works (beginner version):
  1) Set SAGEMAKER_WAIT=false so each script starts a job and returns quickly
  2) Start all three scripts as separate processes
  3) Poll AWS until every training job is Completed (or Failed)
  4) Tell you to run the ensemble next

IMPORTANT:
  First upload data:
    python -m src.training.prepare_and_upload_training_data

Then:
    python -m src.training.run_all_models_parallel
"""

import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from src.training.sagemaker_helpers import create_boto_session, require_sagemaker_config
from src.utils.config import load_config


def launch_one(module_name, env_extra):
    """
    Start one training module as a subprocess with extra env vars.

    Output:
      (module_name, returncode)
    """
    print(f"[parallel] launching {module_name} ...")
    env = dict(**__import__("os").environ)
    env.update(env_extra)
    completed = subprocess.run(
        [sys.executable, "-m", module_name],
        env=env,
    )
    return module_name, completed.returncode


def read_job_names(project_root):
    """Read latest_job.json files written by each trainer (wait=False mode)."""
    models = ["xgboost", "prophet", "deepar"]
    jobs = {}
    for model in models:
        path = project_root / "data" / "curated" / "models" / model / "latest_job.json"
        if path.exists():
            with open(path, "r", encoding="utf-8") as f:
                payload = json.load(f)
            jobs[model] = payload.get("job_name")
    return jobs


def poll_training_jobs(config, job_names, poll_seconds=60):
    """
    Poll SageMaker until all jobs finish.

    Input:
      job_names — dict model -> job_name
    Output:
      dict model -> final status
    """
    print("Polling SageMaker training jobs ...")
    sm = create_boto_session(config).client("sagemaker")
    pending = dict(job_names)
    finals = {}

    while pending:
        for model, job_name in list(pending.items()):
            resp = sm.describe_training_job(TrainingJobName=job_name)
            status = resp["TrainingJobStatus"]
            print(f"  {model} / {job_name}: {status}")
            if status in ("Completed", "Failed", "Stopped"):
                finals[model] = status
                del pending[model]
        if pending:
            print(f"  Waiting {poll_seconds}s before next poll ...")
            time.sleep(poll_seconds)

    return finals


def main():
    """Launch all three SageMaker jobs in parallel, then poll."""
    print("=" * 60)
    print("Inventra AI - Step 6d: SageMaker parallel training")
    print("=" * 60)

    try:
        config = load_config()
        config = require_sagemaker_config(config)

        if str(config.get("TRAIN_LOCAL_MODE", "false")).lower() == "true":
            print(
                "ERROR: TRAIN_LOCAL_MODE=true.\n"
                "For SageMaker parallel jobs, set TRAIN_LOCAL_MODE=false in .env"
            )
            sys.exit(1)

        # Force wait=False for the child processes so they return after submit
        env_extra = {
            "TRAIN_LOCAL_MODE": "false",
            "SAGEMAKER_WAIT": "false",
        }

        jobs = [
            "src.training.train_xgboost",
            "src.training.train_prophet",
            "src.training.train_deepar",
        ]

        launch_results = {}
        with ThreadPoolExecutor(max_workers=3) as pool:
            futures = [pool.submit(launch_one, name, env_extra) for name in jobs]
            for future in as_completed(futures):
                name, code = future.result()
                launch_results[name] = code
                print(f"[parallel] submit finished: {name} (exit={code})")

        failed_launch = [n for n, c in launch_results.items() if c != 0]
        if failed_launch:
            print("Some jobs failed to launch:", failed_launch)
            sys.exit(1)

        project_root = Path(config["PROJECT_ROOT"])
        job_names = read_job_names(project_root)
        print("Submitted job names:", job_names)
        if len(job_names) < 3:
            print("WARNING: expected 3 job names; check latest_job.json files.")

        finals = poll_training_jobs(config, job_names)
        print()
        print("Final statuses:")
        for model, status in finals.items():
            print(f"  {model}: {status}")

        if any(status != "Completed" for status in finals.values()):
            print("One or more SageMaker jobs failed. Check the AWS console logs.")
            sys.exit(1)

        print()
        print("All SageMaker training jobs Completed.")
        print("Next steps:")
        print("  1) Re-run each trainer with SAGEMAKER_WAIT=true to download artifacts,")
        print("     OR use the AWS console / collect scripts.")
        print("  2) For a simple path, run one-by-one with wait=true:")
        print("       python -m src.training.train_xgboost")
        print("       python -m src.training.train_prophet")
        print("       python -m src.training.train_deepar")
        print("  3) Then: python -m src.training.dynamic_weighted_ensemble")

    except Exception as error:
        print("ERROR in Step 6d:", error)
        sys.exit(1)


if __name__ == "__main__":
    main()
