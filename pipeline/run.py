import argparse
import logging
import sys
import time

from pipeline.config import API_HOST, API_PORT, DATA_DIR, SOURCE_FILE
from pipeline.logger import setup_logging

def run_etl(log: logging.Logger, force: bool = False) -> None:
    from pipeline.clean import clean_and_validate_data
    from pipeline.extract import read_file
    from pipeline.load import load_to_mysql

    t0 = time.perf_counter()
    log.info("=== Part 1: Load raw data ===")
    #raw_file_path = read_file(SOURCE_FILE, DATA_DIR)
    raw_file_path = read_file(SOURCE_FILE, DATA_DIR, force=force)
    if raw_file_path is None:      
        log.info("Skipping Part 2 and Part 3 - source file was already processed (see archive/).")
        return
    log.info("=== Part 2: Clean & Validate Data ===")
    clean_file_path = clean_and_validate_data(raw_file_path, str(DATA_DIR))

    log.info("=== Part 3: Load into database ===")
    #load_to_mysql(clean_file_path)
    load_to_mysql(clean_file_path, str(DATA_DIR) + "/stats")
    log.info("Pipeline finished in %.1fs.", time.perf_counter() - t0)


def start_api(log: logging.Logger) -> None:
    import uvicorn
    from api.main import app

    log.info("=== Part 4: Starting API on http://%s:%s (docs: /docs) ===", API_HOST, API_PORT)
    # log_config=None -> uvicorn uses our root handlers, so API logs land in the same file
    uvicorn.run(app, host=API_HOST, port=API_PORT, log_config=None, log_level="info")
    log.info("API stopped.")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m pipeline.run", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--api-only", action="store_true", help="skip the ETL and only start the API")
    parser.add_argument("--skip-api", action="store_true", help="run the ETL only, do not start the API")
    parser.add_argument("--force", action="store_true", help="re-run the ETL even if the source was already processed")    
    args = parser.parse_args(argv)

    log_file = setup_logging()
    log = logging.getLogger("pipeline")
    log.info("=" * 70)
    log.info("NEW RUN | log file: %s", log_file)

    try:
        if not args.api_only:
            run_etl(log, force=args.force)
        if not args.skip_api:
            start_api(log)
    except KeyboardInterrupt:
        log.info("Stopped by user (Ctrl+C).")
    except Exception:
        log.exception("Run FAILED")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())    