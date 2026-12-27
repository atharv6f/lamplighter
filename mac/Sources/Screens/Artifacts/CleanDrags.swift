// Cleans what is dragged out of a page. WebKit starts such a drag with a
// method of AppKit's that Apple calls old, and that Swift code may neither
// override nor call. So the page's view gets its own version while the app
// runs, as Objective-C allows, and that one calls AppKit's.

import AppKit

/// Cleans what is dragged out of a page.
@MainActor enum CleanDrags {
    static let start = NSSelectorFromString(
        "dragImage:at:offset:event:pasteboard:source:slideBack:")

    /// Whether the view has its own version, which the first look at this
    /// puts in place. False when AppKit no longer has the method: WebKit
    /// then starts drags some other way, and no page is shown. That WebKit
    /// still calls the method is tried by hand on each new macOS.
    static let isOn: Bool = {
        let own = #selector(WalledWebView.cleanAndDrag(_:at:offset:event:board:source:slideBack:))
        guard let old = class_getInstanceMethod(NSView.self, start),
            let new = class_getInstanceMethod(WalledWebView.self, own)
        else { return false }
        return class_addMethod(
            WalledWebView.self, start, method_getImplementation(new), method_getTypeEncoding(old))
    }()
}

extension WalledWebView {
    /// Takes the old method's place, so it takes the same values. What is
    /// dragged is on the board already.
    @objc fileprivate func cleanAndDrag(
        _ image: NSImage, at place: NSPoint, offset: NSSize, event: NSEvent?,
        board: NSPasteboard, source: NSObject, slideBack: Bool
    ) {
        CopiedFromPage.cleanDrag(board)
        guard let event, let code = class_getMethodImplementation(NSView.self, CleanDrags.start)
        else { return }
        typealias Drag =
            @convention(c) (
                NSObject, Selector, NSImage, NSPoint, NSSize, NSEvent, NSPasteboard, NSObject, Bool
            ) -> Void
        unsafeBitCast(code, to: Drag.self)(
            self, CleanDrags.start, image, place, offset, event, board, source, slideBack)
    }
}
