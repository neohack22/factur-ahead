import os
from dotenv import load_dotenv

load_dotenv()


def _f(name, default=None):
    v = os.getenv(name)
    return float(v) if v not in (None, "") else default


# --- Mistral
MISTRAL_API_KEY = os.getenv("MISTRAL_API_KEY")
LARGE_MODEL = os.getenv("MISTRAL_LARGE_MODEL", "mistral-large-latest")   # exact Mistral Large 4 id
SMALL_MODEL = os.getenv("MISTRAL_SMALL_MODEL", "mistral-small-latest")   # critic, drafter
PRICE_LARGE_IN, PRICE_LARGE_OUT = _f("PRICE_LARGE_IN", 2.0), _f("PRICE_LARGE_OUT", 6.0)   # USD / 1M tokens
PRICE_SMALL_IN, PRICE_SMALL_OUT = _f("PRICE_SMALL_IN", 0.1), _f("PRICE_SMALL_OUT", 0.3)

# --- Timestral
TIMESTRAL_MODEL = os.getenv("TIMESTRAL_MODEL", "mistralai/Timestral-5M")  # Timestral-209M for final results
HORIZON = int(_f("HORIZON", 28))
HOLDOUT_DAYS = int(_f("HOLDOUT_DAYS", 28))
BATCH_SIZE = int(_f("BATCH_SIZE", 256))
TOP_CUSTOMERS = int(_f("TOP_CUSTOMERS", 200))       # per-customer collection forecasts (UC1)

# --- Business assumptions (state them to the jury). Empty = derived from the data.
CASH_BALANCE_AT_AS_OF = _f("CASH_BALANCE_AT_AS_OF")  # if set, overrides opening balance + bank flows
OPENING_BALANCE_EUR = _f("OPENING_BALANCE_EUR", 0.0)  # balance before the first bank movement
CASH_THRESHOLD_EUR = _f("CASH_THRESHOLD_EUR")         # default: 10 days of average outflows
VAT_PAYMENT_DAY = int(_f("VAT_PAYMENT_DAY", 24))      # VAT of month M paid around this day of M+1
MONTHLY_PAYROLL_EUR = _f("MONTHLY_PAYROLL_EUR")       # for EBE; default: payroll found in bank_movements
MONTHLY_TAXES_EUR = _f("MONTHLY_TAXES_EUR", 0.0)      # impôts et taxes (excl. VAT, corporate tax)
MARGIN_RATE_THRESHOLD = _f("MARGIN_RATE_THRESHOLD", 0.28)

# --- Storage: CH_LOCAL=1 -> embedded chDB (no cloud needed, for development)
CH_LOCAL = os.getenv("CH_LOCAL", "0") == "1"
CH_LOCAL_PATH = os.getenv("CH_LOCAL_PATH", "data/chdb")
