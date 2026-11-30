"""Vietnamese presentation formatting. Internal values remain ISO/date/numeric."""
from datetime import date, datetime
from math import isfinite


def date_vi(value):
    if isinstance(value, datetime):
        value=value.date()
    elif isinstance(value, date):
        pass
    elif isinstance(value,str):
        try:
            value=date.fromisoformat(value[:10])
        except ValueError:
            return "Chưa có"
    else:
        return "Chưa có"
    return value.strftime("%d/%m/%Y")


def datetime_vi(value):
    stamp=value if isinstance(value,datetime) else datetime.fromisoformat(str(value)[:19])
    return stamp.strftime("%H:%M:%S – %d/%m/%Y")


def number_vi(value,decimals=2,missing="Chưa có"):
    try:
        number=float(value)
    except (TypeError,ValueError,OverflowError):
        return missing
    if not isfinite(number):
        return missing
    sign="−" if number<0 else ""
    rendered=f"{abs(number):.{decimals}f}"
    if "." in rendered:
        whole,frac=rendered.split(".",1)
    else:
        whole,frac=rendered,""
    whole=whole[::-1]
    whole=".".join(whole[i:i+3] for i in range(0,len(whole),3))[::-1]
    if decimals:
        frac=frac.rstrip("0").rstrip(".")
        if frac:
            return f"{sign}{whole},{frac}"
    return f"{sign}{whole}"


def percent_vi(value,decimals=2):
    formatted=number_vi(value,decimals,missing="Chưa có")
    return formatted if formatted=="Chưa có" else f"{formatted}%"


def volume_vi(value):
    return number_vi(value,0,missing="Chưa có")
