// A document's page as a PDF: the page the app draws, laid out on sheets of
// paper by the Mac's own printing.

import AppKit
import Core
import WebKit

/// Makes a PDF of a page, sheet by sheet.
@MainActor enum PaperFile {
    /// An inch at each side, in points.
    private static let margin: CGFloat = 72

    /// The PDF, or nil when it couldn't be made. `color` is the page's own,
    /// which on paper goes to the edge of the sheet. A page that takes longer
    /// than `timeLimit` is given up, so that it doesn't keep the menu waiting.
    static func pdf(
        of html: String, on color: String, timeLimit: Duration = .seconds(30)
    ) async -> Data? {
        guard case .ready(let settings) = await PageWalls.shared.configuration() else {
            return nil
        }
        // The shade of a note and the color of a bar are backgrounds.
        settings.preferences.shouldPrintBackgrounds = true
        let info = NSPrintInfo()
        info.topMargin = margin
        info.bottomMargin = margin
        info.leftMargin = margin
        info.rightMargin = margin
        info.isHorizontallyCentered = false
        info.isVerticallyCentered = false
        guard let printed = await PrintedPage(settings, info, timeLimit).printed(html)
        else { return nil }
        return filled(printed, with: color)
    }

    /// The same sheets with the color behind them. The Mac's printing leaves
    /// the margins white, whatever the page's color is.
    private static func filled(_ data: Data, with color: String) -> Data? {
        guard color.lowercased() != "#ffffff" else { return data }
        guard let behind = shade(color), let source = CGDataProvider(data: data as CFData),
            let old = CGPDFDocument(source)
        else { return nil }
        let new = NSMutableData()
        guard let target = CGDataConsumer(data: new),
            let context = CGContext(consumer: target, mediaBox: nil, nil)
        else { return nil }
        for number in 1...max(old.numberOfPages, 1) {
            guard let page = old.page(at: number) else { return nil }
            var sheet = page.getBoxRect(.mediaBox)
            context.beginPage(mediaBox: &sheet)
            context.setFillColor(behind)
            context.fill(sheet)
            context.drawPDFPage(page)
            context.endPage()
        }
        context.closePDF()
        return new as Data
    }

    /// The color of `#` and six hex digits.
    private static func shade(_ color: String) -> CGColor? {
        guard color.count == 7, let value = Int(color.dropFirst(), radix: 16) else { return nil }
        let parts = [16, 8, 0].map { CGFloat(value >> $0 & 0xff) / 255 }
        return CGColor(srgbRed: parts[0], green: parts[1], blue: parts[2], alpha: 1)
    }
}

/// A page nobody sees, which is printed once into a file.
@MainActor private final class PrintedPage: NSObject, WKNavigationDelegate {
    private let view: WKWebView
    private let info: NSPrintInfo
    private let timeLimit: Duration
    /// Printing needs a window, though it is never put on the screen.
    private let window: NSWindow
    private var firstLoadToCome = true
    private var loaded: CheckedContinuation<Bool, Never>?
    private var ended: CheckedContinuation<Bool, Never>?

    init(_ configuration: WKWebViewConfiguration, _ info: NSPrintInfo, _ timeLimit: Duration) {
        let sheet = NSRect(origin: .zero, size: info.paperSize)
        view = WKWebView(frame: sheet, configuration: configuration)
        window = NSWindow(
            contentRect: sheet, styleMask: .borderless, backing: .buffered, defer: true)
        window.isReleasedWhenClosed = false
        self.info = info
        self.timeLimit = timeLimit
        super.init()
        window.contentView = view
        view.navigationDelegate = self
    }

    /// Loads the page, prints it, and gives what was printed.
    func printed(_ html: String) async -> Data? {
        let timer = Task {
            try? await Task.sleep(for: timeLimit)
            if !Task.isCancelled { giveUp() }
        }
        defer { timer.cancel() }
        let isThere = await withCheckedContinuation { continuation in
            loaded = continuation
            view.loadHTMLString(WalledText.page(html), baseURL: WalledText.url)
        }
        guard isThere else { return nil }
        // The Mac prints into a file and into nothing else.
        let folder = FileManager.default.temporaryDirectory
            .appending(path: "document-\(UUID().uuidString)", directoryHint: .isDirectory)
        defer { try? FileManager.default.removeItem(at: folder) }
        do {
            try FileManager.default.createDirectory(
                at: folder, withIntermediateDirectories: true,
                attributes: [.posixPermissions: 0o700])
        } catch { return nil }
        let file = folder.appending(path: "document.pdf")
        guard await prints(into: file) else { return nil }
        return FileManager.default.contents(atPath: file.path)
    }

    private func prints(into file: URL) async -> Bool {
        info.jobDisposition = .save
        info.dictionary()[NSPrintInfo.AttributeKey.jobSavingURL] = file
        let printing = view.printOperation(with: info)
        printing.showsPrintPanel = false
        printing.showsProgressPanel = false
        // WebKit's own printing view has no size, and prints nothing without.
        printing.view?.frame = NSRect(origin: .zero, size: info.paperSize)
        return await withCheckedContinuation { continuation in
            ended = continuation
            printing.runModal(
                for: window, delegate: self,
                didRun: #selector(printingDidEnd(_:success:contextInfo:)), contextInfo: nil)
        }
    }

    /// The Mac calls this from the thread it prints on, not from the main one.
    @objc nonisolated private func printingDidEnd(
        _ printing: NSPrintOperation, success: Bool, contextInfo: UnsafeMutableRawPointer?
    ) {
        Task { @MainActor in answerPrint(success) }
    }

    private func answerPrint(_ isPrinted: Bool) {
        ended?.resume(returning: isPrinted)
        ended = nil
    }

    private func giveUp() {
        answerLoad(false)
        answerPrint(false)
    }

    private func answerLoad(_ isThere: Bool) {
        loaded?.resume(returning: isThere)
        loaded = nil
    }

    /// The page goes nowhere, as the one on the screen doesn't.
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction) async
        -> WKNavigationActionPolicy
    {
        let inPageItself = action.targetFrame?.isMainFrame ?? true
        let allowed = WalledMoves.allows(
            action.request.url?.absoluteString ?? "", inPageItself: inPageItself,
            isItsFirstLoad: firstLoadToCome, isReload: false)
        if inPageItself { firstLoadToCome = false }
        return allowed ? .allow : .cancel
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) { answerLoad(true) }

    func webView(
        _ webView: WKWebView, didFail navigation: WKNavigation!, withError error: any Error
    ) { answerLoad(false) }

    func webView(
        _ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!,
        withError error: any Error
    ) { answerLoad(false) }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) { giveUp() }
}
