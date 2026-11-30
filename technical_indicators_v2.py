
"""
F0-Mentor Technical Indicators V2
=================================

Read normalized daily OHLCV from SQLite and calculate:
- SMA20 / SMA50
- RSI14 using Wilder smoothing with SMA initialization
- MACD(12, 26, 9)
- VMA20
- RVOL using the previous 20 completed sessions
- OBV
- ATR14 using Wilder smoothing with SMA initialization
- ATR percentage
- Daily return

Run from the project root:
    python technical_indicators_v2.py
    python technical_indicators_v2.py --symbols ACB FPT
    python technical_indicators_v2.py --symbol FPT

Output:
    data/technical_indicators_v2/ACB_indicators.csv
    ...
    data/technical_indicators_v2/indicator_summary.csv
"""

from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

import pandas as pd


DEFAULT_DB = Path("data/f0_mentor.db")
OUTPUT_DIR = Path("data/technical_indicators_v2")

DEFAULT_SYMBOLS = ["ACB", "FPT", "HPG", "MSN", "VHM"]

RSI_PERIOD = 14
ATR_PERIOD = 14


def load_ohlcv(db_path: Path, symbol: str) -> pd.DataFrame:
    """Load and validate normalized daily OHLCV data from SQLite."""

    if not db_path.exists():
        raise FileNotFoundError(
            f"Không tìm thấy database: {db_path}. "
            "Hãy chạy data_manager.py trước."
        )

    query = """
        SELECT
            symbol,
            trading_date,
            open,
            high,
            low,
            close,
            volume,
            value
        FROM daily_ohlcv
        WHERE symbol = ?
        ORDER BY trading_date ASC
    """

    with sqlite3.connect(db_path) as conn:
        df = pd.read_sql_query(
            query,
            conn,
            params=(symbol.upper(),)
        )

    if df.empty:
        raise ValueError(
            f"Không có dữ liệu cho {symbol} trong bảng daily_ohlcv."
        )

    df["trading_date"] = pd.to_datetime(
        df["trading_date"],
        errors="raise"
    )

    numeric_columns = [
        "open",
        "high",
        "low",
        "close",
        "volume",
        "value",
    ]

    for column in numeric_columns:
        df[column] = pd.to_numeric(
            df[column],
            errors="coerce"
        )

    if df[numeric_columns].isna().any().any():
        raise ValueError(
            f"{symbol}: phát hiện dữ liệu số bị thiếu hoặc không hợp lệ."
        )

    df = (
        df.sort_values("trading_date")
        .reset_index(drop=True)
    )

    if df["trading_date"].duplicated().any():
        raise ValueError(
            f"{symbol}: database có ngày giao dịch bị trùng."
        )

    # Basic OHLC validation.
    if (df[["open", "high", "low", "close"]] <= 0).any().any():
        raise ValueError(
            f"{symbol}: phát hiện giá OHLC không dương."
        )

    if (df["volume"] < 0).any():
        raise ValueError(
            f"{symbol}: phát hiện khối lượng giao dịch âm."
        )

    if (df["high"] < df["low"]).any():
        raise ValueError(
            f"{symbol}: có phiên High thấp hơn Low."
        )

    if (
        df["high"] < df[["open", "close"]].max(axis=1)
    ).any():
        raise ValueError(
            f"{symbol}: High thấp hơn Open hoặc Close."
        )

    if (
        df["low"] > df[["open", "close"]].min(axis=1)
    ).any():
        raise ValueError(
            f"{symbol}: Low cao hơn Open hoặc Close."
        )

    return df


def wilder_average(
    series: pd.Series,
    period: int
) -> pd.Series:
    """
    Wilder smoothing with SMA initialization.

    Initial value:
        SMA of the first `period` valid observations.

    Subsequent values:
        ((period - 1) * previous_average + current_value) / period
    """

    if period <= 0:
        raise ValueError("period phải lớn hơn 0.")

    source = pd.to_numeric(
        series,
        errors="coerce"
    )

    result = pd.Series(
        float("nan"),
        index=source.index,
        dtype="float64"
    )

    valid_positions = [
        position
        for position, value in enumerate(source.tolist())
        if pd.notna(value)
    ]

    if len(valid_positions) < period:
        return result

    # Initialize using the first `period` valid observations.
    seed_positions = valid_positions[:period]

    initial_values = [
        float(source.iloc[position])
        for position in seed_positions
    ]

    previous_average = sum(initial_values) / period

    seed_position = seed_positions[-1]
    result.iloc[seed_position] = previous_average

    # Apply Wilder's recursive smoothing.
    for position in range(seed_position + 1, len(source)):

        current_value = source.iloc[position]

        if pd.isna(current_value):
            continue

        current_value = float(current_value)

        previous_average = (
            (period - 1) * previous_average + current_value
        ) / period

        result.iloc[position] = previous_average

    return result


def calculate_indicators(
    df: pd.DataFrame
) -> pd.DataFrame:
    """Calculate indicators using current and past data only."""

    result = df.copy()

    close = result["close"]
    high = result["high"]
    low = result["low"]
    volume = result["volume"]

    # =========================================================
    # 1. TREND INDICATORS: SMA20 and SMA50
    # =========================================================

    result["sma_20"] = close.rolling(
        window=20,
        min_periods=20
    ).mean()

    result["sma_50"] = close.rolling(
        window=50,
        min_periods=50
    ).mean()

    # =========================================================
    # 2. MOMENTUM INDICATOR: RSI14 - WILDER METHOD
    # =========================================================

    change = close.diff()

    gain = change.clip(lower=0)
    loss = -change.clip(upper=0)

    avg_gain = wilder_average(
        gain,
        RSI_PERIOD
    )

    avg_loss = wilder_average(
        loss,
        RSI_PERIOD
    )

    relative_strength = (
        avg_gain / avg_loss.replace(0, float("nan"))
    )

    rsi = 100 - (100 / (1 + relative_strength))

    # Edge cases.
    rsi = rsi.mask(
        (avg_loss == 0) & (avg_gain > 0),
        100
    )

    rsi = rsi.mask(
        (avg_loss == 0) & (avg_gain == 0),
        50
    )

    result["rsi_14"] = rsi

    # =========================================================
    # 3. MOMENTUM INDICATOR: MACD(12, 26, 9)
    # =========================================================

    ema_12 = close.ewm(
        span=12,
        adjust=False,
        min_periods=12
    ).mean()

    ema_26 = close.ewm(
        span=26,
        adjust=False,
        min_periods=26
    ).mean()

    result["macd"] = ema_12 - ema_26

    result["macd_signal"] = result["macd"].ewm(
        span=9,
        adjust=False,
        min_periods=9
    ).mean()

    result["macd_histogram"] = (
        result["macd"] - result["macd_signal"]
    )

    # =========================================================
    # 4. VOLUME INDICATORS: VMA20 and RVOL
    # =========================================================

    result["vma_20"] = volume.rolling(
        window=20,
        min_periods=20
    ).mean()

    # RVOL denominator uses the previous 20 completed sessions.
    # The current session's volume is excluded from its own baseline.
    previous_vma_20 = volume.shift(1).rolling(
        window=20,
        min_periods=20
    ).mean()

    result["rvol"] = (
        volume / previous_vma_20.where(previous_vma_20 != 0)
    )

    # =========================================================
    # 5. VOLUME INDICATOR: OBV
    # =========================================================

    direction = close.diff().apply(
        lambda value: (
            1 if value > 0
            else (-1 if value < 0 else 0)
        )
    )

    if len(direction) > 0:
        direction.iloc[0] = 0

    result["obv"] = (
        direction * volume
    ).cumsum()

    # =========================================================
    # 6. VOLATILITY INDICATOR: TRUE RANGE and ATR14
    # =========================================================

    previous_close = close.shift(1)

    true_range = pd.concat(
        [
            high - low,
            (high - previous_close).abs(),
            (low - previous_close).abs(),
        ],
        axis=1
    ).max(axis=1)

    result["true_range"] = true_range

    result["atr_14"] = wilder_average(
        true_range,
        ATR_PERIOD
    )

    # Normalize ATR by the closing price.
    result["atr_percent"] = (
        result["atr_14"] / close
    ) * 100

    # =========================================================
    # 7. RETURN: DAILY CLOSE-TO-CLOSE RETURN
    # =========================================================

    result["daily_return"] = close.pct_change()

    return result


def save_symbol_output(
    symbol: str,
    df: pd.DataFrame,
    output_dir: Path
) -> Path:

    output_dir.mkdir(
        parents=True,
        exist_ok=True
    )

    output_path = (
        output_dir / f"{symbol}_indicators.csv"
    )

    export_df = df.copy()

    export_df["trading_date"] = (
        export_df["trading_date"]
        .dt.strftime("%Y-%m-%d")
    )

    export_df.to_csv(
        output_path,
        index=False,
        encoding="utf-8-sig"
    )

    return output_path


def safe_float(value):
    """Convert a value to float, preserving missing values as None."""

    if pd.isna(value):
        return None

    return float(value)


def build_summary(
    symbol: str,
    df: pd.DataFrame,
    output_path: Path
) -> dict:

    latest = df.iloc[-1]

    indicator_columns = [
        "sma_20",
        "sma_50",
        "rsi_14",
        "macd",
        "macd_signal",
        "macd_histogram",
        "vma_20",
        "rvol",
        "obv",
        "atr_14",
        "atr_percent",
    ]

    ready_rows = int(
        df[indicator_columns]
        .notna()
        .all(axis=1)
        .sum()
    )

    return {
        "symbol": symbol,
        "rows": len(df),

        "first_date": (
            df["trading_date"]
            .min()
            .strftime("%Y-%m-%d")
        ),

        "last_date": (
            df["trading_date"]
            .max()
            .strftime("%Y-%m-%d")
        ),

        "latest_close": safe_float(latest["close"]),
        "sma_20": safe_float(latest["sma_20"]),
        "sma_50": safe_float(latest["sma_50"]),
        "rsi_14": safe_float(latest["rsi_14"]),

        "macd": safe_float(latest["macd"]),
        "macd_signal": safe_float(latest["macd_signal"]),
        "macd_histogram": safe_float(
            latest["macd_histogram"]
        ),

        "vma_20": safe_float(latest["vma_20"]),
        "rvol": safe_float(latest["rvol"]),
        "obv": safe_float(latest["obv"]),

        "true_range": safe_float(latest["true_range"]),
        "atr_14": safe_float(latest["atr_14"]),
        "atr_percent": safe_float(latest["atr_percent"]),
        "daily_return": safe_float(latest["daily_return"]),

        "rows_all_indicators_ready": ready_rows,
        "csv_file": str(output_path),
    }


def parse_args() -> argparse.Namespace:

    parser = argparse.ArgumentParser(
        description=(
            "Calculate F0-Mentor technical indicators V2."
        )
    )

    parser.add_argument(
        "--db-path",
        default=str(DEFAULT_DB)
    )

    parser.add_argument(
        "--output-dir",
        default=str(OUTPUT_DIR)
    )

    parser.add_argument(
        "--symbols",
        nargs="+",
        default=DEFAULT_SYMBOLS
    )

    parser.add_argument(
        "--symbol",
        help="Process one symbol only."
    )

    return parser.parse_args()


def main() -> None:

    args = parse_args()

    db_path = Path(args.db_path)
    output_dir = Path(args.output_dir)

    if args.symbol:
        symbols = [args.symbol.upper()]
    else:
        symbols = [
            symbol.upper()
            for symbol in args.symbols
        ]

    summaries = []

    print(
        "========== F0-MENTOR TECHNICAL INDICATORS V2 =========="
    )

    print("Database:", db_path.resolve())
    print("Output directory:", output_dir.resolve())
    print("Symbols:", ", ".join(symbols))

    for symbol in symbols:

        df = load_ohlcv(
            db_path,
            symbol
        )

        result = calculate_indicators(df)

        output_path = save_symbol_output(
            symbol,
            result,
            output_dir
        )

        summary = build_summary(
            symbol,
            result,
            output_path
        )

        summaries.append(summary)

        print(
            f"{symbol}: "
            f"rows={len(result)}, "
            f"latest={summary['last_date']}, "
            f"RSI14={summary['rsi_14']}, "
            f"RVOL={summary['rvol']}, "
            f"ATR14={summary['atr_14']}, "
            f"ATR%={summary['atr_percent']}"
        )

        print("  Saved:", output_path)

    summary_df = pd.DataFrame(summaries)

    summary_path = (
        output_dir / "indicator_summary.csv"
    )

    summary_path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    summary_df.to_csv(
        summary_path,
        index=False,
        encoding="utf-8-sig"
    )

    print("\n========== LATEST INDICATOR SUMMARY ==========")
    print(summary_df.to_string(index=False))

    print(
        "\nSummary saved:",
        summary_path.resolve()
    )

    print("\nTechnical Indicators V2 completed.")


if __name__ == "__main__":
    main()
