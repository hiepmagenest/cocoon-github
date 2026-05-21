import hashlib
import hmac
import time


def shop_auth():
    timest = int(time.time())
    host = "https://partner.shopeemobile.com"
    path = "/api/v2/shop/auth_partner"
    redirect_url = "https://www.baidu.com/"
    partner_id = 80001
    tmp = "test...."
    partner_key = tmp.encode()
    tmp_base_string = "%s%s%s" % (partner_id, path, timest)
    base_string = tmp_base_string.encode()
    sign = hmac.new(partner_key, base_string, hashlib.sha256).hexdigest()
    ##generate api
    url = host + path + "?partner_id=%s&timestamp=%s&sign=%s&redirect=%s" % (partner_id, timest, sign, redirect_url)
    print(url)


def sign_lazada_params(app_secret: str, api_endpoint: str, data: dict):
    result = data.copy()
    if 'timestamp' not in result:
        result['timestamp'] = int(time.time()) * 1000
    if 'sign_method' not in result:
        result['sign_method'] = 'sha256'

    sorted_dict = sorted(result)
    parameters_str = "%s%s" % (api_endpoint, ''.join('%s%s' % (key, result[key]) for key in sorted_dict))
    sign = hmac.new(
        app_secret.encode(encoding="utf-8"),
        parameters_str.encode(encoding="utf-8"),
        digestmod=hashlib.sha256
    )
    sign = sign.hexdigest().upper()
    result['sign'] = sign
    return result
