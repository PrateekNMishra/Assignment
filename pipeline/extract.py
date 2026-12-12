import logging
import os
import shutil
from datetime import datetime

import pandas as pd

log = logging.getLogger("pipeline.extract")

def read_file(file_path, data_dir, force=False):
    file_path = str(file_path)
    archive_dir = os.path.join(os.path.dirname(file_path), "archive")
    archived_copy = os.path.join(archive_dir, os.path.basename(file_path))

    if not force and os.path.isfile(archived_copy):
        log.warning("SKIPPED: %s already exists in archive - nothing new to process "
                    "(use --force to re-process).", archived_copy)
        return None

    raw_dir = os.path.join(str(data_dir), "raw")
    os.makedirs(raw_dir, exist_ok=True)
    log.info("Directory ready: %s", raw_dir)

    from_archive = False
    if not os.path.isfile(file_path):
        if os.path.isfile(archived_copy):
            log.warning("Source %s not found; using archived copy %s", file_path, archived_copy)
            file_path, from_archive = archived_copy, True
        else:
            raise FileNotFoundError(f"File {file_path} not found (also not in archive).")        

    log.info("Reading source file: %s", file_path)
    if file_path.endswith(".csv"):
        #df = pd.read_csv(file_path)        
        df = pd.read_csv(file_path, dtype=str, keep_default_na=False)        
    elif file_path.endswith(".xlsx"):
        #sheets = pd.read_excel(file_path, sheet_name=None)
        sheets = pd.read_excel(file_path, sheet_name=None, dtype=str, keep_default_na=False)        
        df = pd.concat(sheets.values(), ignore_index=True)
    else:
        raise ValueError(f"Unsupported file type: {file_path} (only .csv / .xlsx)")
    log.info("Source rows: %s, columns: %s", f"{len(df):,}", list(df.columns))

    final_filename = f"online_retail_data_{datetime.now().strftime('%Y%m%d')}.csv"
    raw_file_path = os.path.join(raw_dir, final_filename)
    df.to_csv(raw_file_path, index=False)
    log.info("Raw file written: %s", raw_file_path)

    if not from_archive:
        try:
            #archive_dir = os.path.join(os.path.dirname(file_path), "archive")
            os.makedirs(archive_dir, exist_ok=True)
            dest = os.path.join(archive_dir, os.path.basename(file_path))
            if os.path.exists(dest):
                stem, ext = os.path.splitext(os.path.basename(file_path))
                dest = os.path.join(archive_dir, f"{stem}_{datetime.now().strftime('%Y%m%d_%H%M%S')}{ext}")
            shutil.move(file_path, dest)
            log.info("Source file moved to archive: %s", dest)
        except Exception:
            log.exception("Could not move source file to archive (pipeline continues)")
    return raw_file_path