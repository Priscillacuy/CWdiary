"""Server-owned model settings for reviews and their follow-up chat."""
import os

import requests
from flask import abort


PROVIDERS = {
    'deepseek': ('DEEPSEEK', 'https://api.deepseek.com', 'deepseek-flash'),
    'qwen': ('DASHSCOPE', 'https://dashscope.aliyuncs.com/compatible-mode/v1', 'qwen3.8-flash'),
}


def available_providers():
    return [name for name, (prefix, _, _) in PROVIDERS.items() if os.getenv(prefix + '_API_KEY')]


def requested_provider(body, default='deepseek'):
    provider = body.get('provider', default)
    if not isinstance(provider, str) or provider not in PROVIDERS:
        abort(400, description='请选择有效的 AI 模型')
    return provider


def model_name(provider):
    prefix, _, default_model = PROVIDERS[provider]
    return os.getenv(prefix + '_MODEL', default_model)


def complete(provider, messages, max_tokens, *, json_output=False):
    prefix, default_url, _ = PROVIDERS[provider]
    key = os.getenv(prefix + '_API_KEY')
    if not key:
        abort(503, description='所选 AI 模型暂不可用')
    body = {'model': model_name(provider), 'messages': messages, 'max_tokens': max_tokens}
    if provider == 'qwen':
        body['enable_thinking'] = False
    else:
        body['thinking'] = {'type': 'disabled'}
    if json_output:
        body['response_format'] = {'type': 'json_object'}
    return requests.post(os.getenv(prefix + '_BASE_URL', default_url).rstrip('/') + '/chat/completions',
                         headers={'Authorization': 'Bearer ' + key}, json=body, timeout=(10, 90),
                         allow_redirects=False)
