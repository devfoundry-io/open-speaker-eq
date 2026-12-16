import Foundation
import SafariServices
import os.log

public final class SafariWebExtensionHandler: NSObject, NSExtensionRequestHandling {
    private static let logger = OSLog(
        subsystem: "io.devfoundry.openspeakereq.SafariExtension",
        category: "SafariWebExtension"
    )

    public func beginRequest(with context: NSExtensionContext) {
        let request = context.inputItems.first as? NSExtensionItem
        let message = request?.userInfo?[SFExtensionMessageKey]

        os_log("Received Safari Web Extension message: %{public}@", log: Self.logger, type: .info, String(describing: message ?? "nil"))

        let response = NSExtensionItem()
        response.userInfo = [
            SFExtensionMessageKey: [
                "status": "ok",
                "engine": "OpenSpeaker EQ Safari Web Extension v2.1.2",
                "received": String(describing: message ?? "none")
            ]
        ]
        context.completeRequest(returningItems: [response], completionHandler: nil)
    }
}
