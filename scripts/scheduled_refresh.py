import sys
import traceback
from datetime import datetime
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
LOG_FILE = PROJECT / "logs" / "refresh.log"
MAX_LOG_BYTES = 1_000_000
ACCURACY_EVERY_H = 20


def main() -> None:
    sys.path.insert(0, str(PROJECT))
    LOG_FILE.parent.mkdir(exist_ok=True)
    if LOG_FILE.exists() and LOG_FILE.stat().st_size > MAX_LOG_BYTES:
        LOG_FILE.replace(LOG_FILE.with_suffix(".old.log"))

    with LOG_FILE.open("a", encoding="utf-8") as log:
        sys.stdout = sys.stderr = log
        print(f"\n--- {datetime.now():%Y-%m-%d %H:%M:%S} ---")
        failed = False
        try:
            from app.data_sources import delta
            sys.argv = ["delta", "--days", "2"]
            delta.main()
        except Exception:
            traceback.print_exc()
            failed = True
        try:
            from app.data_sources import iv_history
            sys.argv = ["iv_history", "--days", "3"]
            iv_history.main()
        except Exception:
            traceback.print_exc()
            failed = True
        try:
            from app.data_sources import delta_strategies
            sys.argv = ["delta_strategies"]
            delta_strategies.main()
        except Exception:
            traceback.print_exc()
            failed = True
        try:
            import time

            from app.evaluation import check_accuracy
            age_h = (time.time() - check_accuracy.RESULTS_CSV.stat().st_mtime) / 3600                 if check_accuracy.RESULTS_CSV.exists() else float("inf")
            if age_h > ACCURACY_EVERY_H:
                from app.data_sources import minute_prices
                sys.argv = ["minute_prices"]
                minute_prices.main()
                sys.argv = ["check_accuracy"]
                check_accuracy.main()
        except Exception:
            traceback.print_exc()
            failed = True
        try:
            from app.ml import position_model
            sys.argv = ["position_model", "--save"]
            position_model.main()
        except Exception:
            traceback.print_exc()
            failed = True
        try:
            from app.jobs import score_all
            score_all.main()
        except Exception:
            traceback.print_exc()
            failed = True
        try:
            from app.alerts import telegram
            telegram.main()
        except Exception:
            traceback.print_exc()
            failed = True
        if failed:
            sys.exit(1)


if __name__ == "__main__":
    main()
