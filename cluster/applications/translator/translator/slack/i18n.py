import enum


class Locale(enum.StrEnum):
    English = "English"
    Japanese = "Japanese"
    Vietnamese = "Vietnamese"


_TRANSLATION_TABLE = {
    "A temporary error has occurred.\nPlease try again.": {
        Locale.Japanese: "一時的なエラーが発生しました。再度お試しください。",
        Locale.Vietnamese: "Đã xảy ra lỗi tạm thời.\nVui lòng thử lại.",
    },
    "An unknown error has occurred": {
        Locale.Japanese: "不明なエラーが発生しました",
        Locale.Vietnamese: "Đã xảy ra lỗi không xác định",
    },
    "You are not available.": {
        Locale.Japanese: "あなたは使用できません。",
        Locale.Vietnamese: "Bạn không có sẵn.",
    },
    "Not available on this channel.": {
        Locale.Japanese: "このチャンネルでは使用できません。",
        Locale.Vietnamese: "Không có sẵn trên kênh này.",
    },
    "You have reached {rate_limit_interval_seconds}-second usage limit. Please wait a moment and try again.": {
        Locale.Japanese: "{rate_limit_interval_seconds}秒間の利用量の限界に達しました。しばらく待ってからもう一度お試しください。",
        Locale.Vietnamese: "Bạn đã đạt giới hạn sử dụng trong {rate_limit_interval_seconds} giây. Vui lòng đợi một lát rồi thử lại.",
    },
}


def translate(text, locale=Locale.English) -> str:
    return _TRANSLATION_TABLE.get(text, {}).get(locale, text)
