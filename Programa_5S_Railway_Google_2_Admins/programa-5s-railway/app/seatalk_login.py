"""SeaTalk native SSO adapted from ORBE. Identity is verified server-side."""
import os
import time
import threading
import httpx

_lock=threading.Lock()
_cached=None
_expiry=0

def configured():
    return bool(os.getenv('SEATALK_APP_ID') and os.getenv('SEATALK_APP_SECRET') and os.getenv('APP_PUBLIC_URL','').startswith('https://'))

def app_token():
    global _cached,_expiry
    with _lock:
        if _cached and time.time()<_expiry-60:
            return _cached
        with httpx.Client(timeout=20,follow_redirects=False) as client:
            r=client.post('https://openapi.seatalk.io/auth/app_access_token',json={'app_id':os.environ['SEATALK_APP_ID'],'app_secret':os.environ['SEATALK_APP_SECRET']})
            r.raise_for_status()
            data=r.json()
        if not isinstance(data,dict) or data.get('code')!=0 or not data.get('app_access_token'):
            raise ValueError('SeaTalk app authorization rejected')
        expiry=float(data.get('expire',0))
        if expiry<=time.time():raise ValueError('SeaTalk app token expired')
        _cached,_expiry=data['app_access_token'],expiry
        return _cached

def employee_from_sso(token):
    with httpx.Client(timeout=20,follow_redirects=False) as client:
        r=client.post('https://openapi.seatalk.io/sso/v2/verify',json={'token':token},headers={'Authorization':'Bearer '+app_token()})
        r.raise_for_status()
        data=r.json()
    if not isinstance(data,dict) or data.get('code')!=0:raise ValueError('SeaTalk token not verified')
    profile=data.get('profile')
    if not isinstance(profile,dict) or not profile.get('employee_code') or not isinstance(profile.get('email'),str):
        raise ValueError('SeaTalk verified identity missing')
    return {'email':profile['email'].strip().lower(),'name':str(profile.get('name') or profile['email'])}
