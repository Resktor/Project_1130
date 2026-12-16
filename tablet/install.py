"""Install the signed local debug build and enroll one explicitly selected USB tablet."""
from pathlib import Path
import sys, subprocess, re, shlex, hashlib
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'backend'))
from app import wifi_robot,usb_robot,transfer
from pair_transfer import prepare

pkg='com.wukong.classroom'
adb=str(usb_robot.adb)
apk=root/'tablet/build/outputs/apk/debug/WritingAgent-debug.apk'

def main():
    rows=subprocess.check_output([adb,'devices','-l'],text=True).splitlines()
    devices=[row.split()[0] for row in rows if re.match(r'^\S+\s+device\s',row)
             and 'usb:' in row and 'AlphaMini' not in row and not row.startswith('emulator-')]
    if len(devices)!=1:sys.exit('请只连接一台已允许 USB 调试的安卓平板，悟空可保持连接。')
    target=devices[0]
    def run(*args,data=None):
        return subprocess.run([adb,'-s',target,*args],input=data,stdout=subprocess.PIPE,check=True,timeout=150).stdout.decode().strip()
    model=run('shell','getprop','ro.product.model')
    if 'arm64-v8a' not in run('shell','getprop','ro.product.cpu.abilist') or int(run('shell','getprop','ro.build.version.sdk'))<26:
        sys.exit('本安装包需要 ARM64 安卓 8 或更高版本。')
    if target==usb_robot.paired_serial() or 'alphamini' in model.lower():sys.exit('不能安装到悟空。')
    print('目标平板',model,flush=True)
    if len(sys.argv)!=2 or sys.argv[1]!=target:sys.exit('确认平板后，请在命令后指定其 USB 序列号。')
    host,pin,token=wifi_robot.pairing()
    key=wifi_robot.camera_key(pin).encode()
    code=f'wukong://{host}:8766?pin={pin}&token={token}'.encode()
    if type(wifi_robot.exchange('/battery').get('percent')) is not int:sys.exit('请检查悟空无线桥接')
    peer=prepare(transfer.folder)
    receipt=run('install','-r',str(apk))
    if 'Success' not in receipt:sys.exit('平板未确认安装')
    run('shell','am','force-stop',pkg)
    for filename,content in [(f'writing-camera-{pin}.key',key),('classroom-robot.pairing',code),('peer.json',peer)]:
        command=f'umask 077; mkdir -p files; cd files && cat > .enroll && chmod 600 .enroll && mv .enroll {filename}'
        run('shell','-T',f'run-as {pkg} sh -c '+shlex.quote(command),data=content)
        digest=run('shell',f'run-as {pkg} sha256sum files/{filename}').split()[0]
        if digest!=hashlib.sha256(content).hexdigest():sys.exit('配对文件校验失败')
    print('安装及三项配对文件校验成功。课堂启动后请核对 Wi-Fi 电量。')
    run('shell','am','start','-n',pkg+'/.MainActivity')
if __name__=='__main__':main()
