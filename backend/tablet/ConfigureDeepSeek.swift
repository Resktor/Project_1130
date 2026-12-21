import AppKit
import Foundation
import Security

let service = "com.wukong.tablet-classroom.deepseek"
let query: [String:Any] = [
    kSecClass as String: kSecClassGenericPassword,
    kSecAttrAccount as String: "model-api-key",
    kSecAttrService as String: service
]
// Use the same signed binary for reading and writing, so the app owns its Keychain item.
if CommandLine.arguments.dropFirst().first == "--read" {
    guard isatty(STDOUT_FILENO) == 0 else {exit(1)}
    var request = query
    request[kSecReturnData as String] = true
    request[kSecMatchLimit as String] = kSecMatchLimitOne
    var result: CFTypeRef?
    guard SecItemCopyMatching(request as CFDictionary, &result) == errSecSuccess,
          let bytes = result as? Data else {exit(1)}
    FileHandle.standardOutput.write(bytes)
    exit(0)
}

final class Check: NSObject, URLSessionTaskDelegate, @unchecked Sendable {
    let done = DispatchSemaphore(value: 0)
    var message = "暂时无法连接 DeepSeek，请检查网络。"
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
    func verify(_ key: String) -> String {
        guard key.hasPrefix("sk-"), key.range(of: "^[!-~]{8,256}$", options:.regularExpression) != nil else {
            return "请粘贴完整的 DeepSeek API Key。"
        }
        let session = URLSession(configuration:.ephemeral, delegate:self, delegateQueue:nil)
        defer {session.invalidateAndCancel()}
        var request = URLRequest(url:URL(string:"https://api.deepseek.com/v1/models")!,timeoutInterval:12)
        request.setValue("Bearer " + key, forHTTPHeaderField:"Authorization")
        session.dataTask(with:request) { data, response, _ in
            defer {self.done.signal()}
            guard let code = (response as? HTTPURLResponse)?.statusCode else {return}
            guard code == 200 else {
                self.message = "DeepSeek 验证未通过（HTTP \(code)），没有保存。"
                return
            }
            guard let data, let json = try? JSONSerialization.jsonObject(with:data) as? [String:Any],
                  let models = json["data"] as? [[String:Any]],
                  models.contains(where: { ["deepseek-flash","deepseek-v4-flash","deepseek-chat"].contains($0["id"] as? String ?? "") })
            else {self.message = "没有找到可用于课堂的模型。";return}
            self.message = ""
        }.resume()
        done.wait()
        return message
    }
}
func save(_ key: String) -> OSStatus {
    let value = [kSecValueData as String: Data(key.utf8)]
    let result = SecItemUpdate(query as CFDictionary,value as CFDictionary)
    if result != errSecItemNotFound {return result}
    var insert=query
    insert[kSecValueData as String]=Data(key.utf8)
    insert[kSecAttrLabel as String]="悟空平板课堂 · DeepSeek"
    return SecItemAdd(insert as CFDictionary,nil)
}
let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let menu = NSMenu()
let edit = NSMenuItem()
menu.addItem(edit)
let submenu = NSMenu(title:"编辑")
submenu.addItem(withTitle:"粘贴", action:#selector(NSText.paste(_:)), keyEquivalent:"v")
submenu.addItem(withTitle:"全选", action:#selector(NSText.selectAll(_:)), keyEquivalent:"a")
edit.submenu=submenu
app.mainMenu=menu
app.activate(ignoringOtherApps:true)
var note = ""
while true {
    let alert=NSAlert()
    alert.messageText="悟空平板课堂 · 配置 DeepSeek"
    alert.informativeText=note+"请粘贴新的 API Key。仅向 DeepSeek 官方接口验证，通过后保存到这台 Mac 的钥匙串。"
    let field=NSSecureTextField(frame:NSRect(x:0,y:0,width:380,height:28))
    field.placeholderString="sk-…"
    field.isAutomaticTextCompletionEnabled=false
    alert.accessoryView=field
    alert.window.initialFirstResponder=field
    alert.addButton(withTitle:"验证并保存")
    alert.addButton(withTitle:"取消")
    guard alert.runModal() == .alertFirstButtonReturn else {print("cancelled");exit(2)}
    let key=field.stringValue.trimmingCharacters(in:.whitespacesAndNewlines)
    field.stringValue=""
    let error=Check().verify(key)
    if !error.isEmpty {note=error+"\n";continue}
    let status=save(key)
    if status == errSecSuccess {
        print("validated-and-saved")
        let info=NSAlert()
        info.messageText="DeepSeek 已连接"
        info.informativeText="已保存到钥匙串。现在可以回到平板课堂。"
        info.runModal()
        exit(0)
    }
    note="无法写入钥匙串（\(status)）。\n"
}
