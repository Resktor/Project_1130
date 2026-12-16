"""Generate the Mac's local TLS identity and the tablet's matching client record."""
import os, subprocess, json, ipaddress, hashlib, ssl, secrets
from pathlib import Path

def prepare(folder):
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    host=ipaddress.IPv4Address(subprocess.check_output(['ipconfig','getifaddr',os.getenv('WK_NETWORK','en0')],text=True).strip())
    if not host.is_private or host.is_loopback:
        raise ValueError('请连接本地 Wi-Fi')
    key=folder/'key.pem'
    cert=folder/'cert.pem'
    config=folder/'peer.json'
    if not key.exists() and not cert.exists():
        subprocess.run(['openssl','req','-x509','-newkey','ec','-pkeyopt','ec_paramgen_curve:prime256v1','-nodes',
                        '-days','730','-subj','/CN=Writing-Classroom','-keyout',str(key),'-out',str(cert)],check=True)
        key.chmod(0o600)
    fingerprint=hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert.read_text())).hexdigest()
    token=json.loads(config.read_text())['token'] if config.exists() else secrets.token_hex(32)
    record=json.dumps(dict(host=str(host),token=token,pin=fingerprint)).encode()
    with os.fdopen(os.open(config,os.O_CREAT|os.O_WRONLY|os.O_TRUNC,0o600),'wb') as f:
        f.write(record)
    return record

if __name__=='__main__':
    prepare(Path.home()/'Library/Application Support/com.miaoqian.wukongwriting.mac/transfer')
