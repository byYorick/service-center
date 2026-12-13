"""Скачивает согласованную JSON-выгрузку предложений по HTTPS по команде оператора."""

import argparse
import json
import os
import sys
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

LIMIT = 1024 * 1024


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="Согласованный адрес HTTPS, без реквизитов доступа.")
    parser.add_argument("--bearer-env", help="Имя переменной окружения с токеном API.")
    args = parser.parse_args()
    address = urlsplit(args.url)
    if address.scheme != "https" or not address.hostname or address.username or address.password:
        parser.error("Нужен адрес HTTPS без логина и пароля.")
    headers = {"Accept": "application/json"}
    if args.bearer_env:
        token = os.environ.get(args.bearer_env)
        if not token:
            parser.error("Переменная с токеном отсутствует.")
        headers["Authorization"] = f"Bearer {token}"
    try:
        with build_opener(NoRedirect()).open(
            Request(args.url, headers=headers), timeout=10
        ) as reply:
            raw = reply.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ValueError
        data = json.loads(raw, parse_float=str)
        if not isinstance(data, dict) or not isinstance(data.get("offers"), list):
            raise TypeError
    except (URLError, ValueError, TypeError, TimeoutError, RecursionError) as exc:
        raise SystemExit("API не вернул выгрузку offers до 1 МиБ по указанному адресу.") from exc
    data = {
        "source": address._replace(query="", fragment="").geturl(),
        "offers": data["offers"],
    }
    json.dump(data, sys.stdout, ensure_ascii=False)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
