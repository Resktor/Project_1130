import Foundation
import AVFoundation
import CoreAudio

enum AgentAudio {
    struct Output: Equatable {
        let uid: String
        let name: String
    }
    static func property<T>(_ id: AudioObjectID, _ key: AudioObjectPropertySelector, _ initial: T) -> T? {
        var address = AudioObjectPropertyAddress(mSelector:key, mScope:kAudioObjectPropertyScopeGlobal, mElement:kAudioObjectPropertyElementMain)
        var result = initial
        var size = UInt32(MemoryLayout<T>.size)
        let status = withUnsafeMutableBytes(of: &result) {
            AudioObjectGetPropertyData(id, &address, 0, nil, &size, $0.baseAddress!)
        }
        return status == noErr ? result : nil
    }

    static func bluetooth() -> Output? {
        guard let id = property(AudioObjectID(kAudioObjectSystemObject), kAudioHardwarePropertyDefaultOutputDevice, AudioDeviceID(0)),
              let kind = property(id, kAudioDevicePropertyTransportType, UInt32(0)),
              [kAudioDeviceTransportTypeBluetooth,kAudioDeviceTransportTypeBluetoothLE].contains(kind),
              property(id, kAudioDevicePropertyDeviceIsAlive, UInt32(0)) == 1 else { return nil }
        func string(_ selector: AudioObjectPropertySelector) -> String? {
            let ptr: Unmanaged<CFString>?? = property(id, selector, Optional<Unmanaged<CFString>>.none)
            return (ptr ?? nil)?.takeRetainedValue() as String?
        }
        guard let uid = string(kAudioDevicePropertyDeviceUID), !uid.isEmpty else {return nil}
        return Output(uid:uid, name:string(kAudioObjectPropertyName) ?? "蓝牙音频")
    }

    static func error(_ message: String) -> NSError {
        NSError(domain:"AgentAudio",code:1,userInfo:[NSLocalizedDescriptionKey:message])
    }

    static func play(_ data: Data, gain: Float, expected: String? = nil) async throws -> String {
        guard let output = bluetooth(), expected == nil || expected == output.uid else {
            throw error("蓝牙输出未就绪，已停止播放")
        }
        let player = try AVAudioPlayer(data:data)
        player.currentDevice = output.uid
        player.volume = min(1,max(0,gain))
        guard player.prepareToPlay(), player.currentDevice == output.uid, bluetooth()==output,
              player.play() else {throw error("无法绑定蓝牙输出")}
        defer {player.stop()}
        let deadline = Date().addingTimeInterval(player.duration+4)
        repeat {
            try await Task.sleep(nanoseconds:50_000_000)
            guard bluetooth()==output, player.currentDevice == output.uid, Date()<deadline else {
                throw error("蓝牙设备已改变，播放停止")
            }
        } while player.isPlaying
        return output.name
    }

    // 16-bit PCM WAV. Preserve all RIFF chunks, including afconvert metadata.
    static func attenuate(_ data: Data, percent: Int) throws -> Data {
        var bytes=[UInt8](data)
        func u16(_ i:Int) -> Int {Int(bytes[i]) | (Int(bytes[i+1])<<8)}
        var i=12, pcm=false
        while i+8<=bytes.count {
            let kind=String(decoding:bytes[i..<i+4],as:UTF8.self)
            let size=u16(i+4) | (u16(i+6)<<16)
            i+=8
            guard i+size<=bytes.count else {break}
            if kind=="fmt ", size>=16 {pcm=u16(i)==1 && u16(i+14)==16}
            if kind=="data", pcm, size%2==0 {
                for j in stride(from:i,to:i+size,by:2) {
                    let sample=Int(Int16(bitPattern:UInt16(u16(j))))*min(100,max(0,percent))/100
                    bytes[j]=UInt8(truncatingIfNeeded:sample)
                    bytes[j+1]=UInt8(truncatingIfNeeded:sample>>8)
                }
                return Data(bytes)
            }
            i+=size+(size%2)
        }
        throw error("无法调节该音频的音量")
    }
}
