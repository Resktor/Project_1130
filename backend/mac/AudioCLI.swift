import Foundation
@main struct AudioCLI {
    static func main() async {
        let args=CommandLine.arguments
        guard let output=AgentAudio.bluetooth() else {exit(2)}
        if args.count==1 {
            print(String(decoding:try! JSONEncoder().encode(["name":output.name,"uid":output.uid]),as:UTF8.self))
            return
        }
        guard args.count==3, let volume=Int(args[1]), (0...100).contains(volume) else {exit(3)}
        do {
            let data=FileHandle.standardInput.readDataToEndOfFile()
            print(try await AgentAudio.play(data,gain:Float(volume)/100, expected:args[2]))
        } catch {FileHandle.standardError.write(Data(error.localizedDescription.utf8));exit(4)}
    }
}
