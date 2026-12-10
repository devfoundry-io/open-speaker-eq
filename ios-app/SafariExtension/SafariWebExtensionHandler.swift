import Foundation
import SafariServices

public final class SafariWebExtensionHandler: NSObject, NSExtensionRequestHandling {
    public func beginRequest(with context: NSExtensionContext) {
        let request = context.inputItems.first as? NSExtensionItem
        let profile = request?.userInfo?[SFExtensionMessageKey] as? String

        let response = NSExtensionItem()
        response.userInfo = [SFExtensionMessageKey: "OpenSpeaker EQ Web Extension active: \(profile ?? "OK")"]
        context.completeRequest(returningItems: [response], completionHandler: nil)
    }
}
