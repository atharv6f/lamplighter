// Slides in the app: their page, which of them is shown, and presenting them
// over the whole screen.

import AppKit
import Core
import Design
import Observation
import SwiftUI
import Words

/// The slides of one artifact while it is open.
@MainActor @Observable final class SlidesShown {
    /// The slide that is shown. Nil until the page has drawn them.
    private(set) var turned: SlidesTurned?

    @ObservationIgnored private(set) var page = WalledPage()
    /// The slide to go back to once the page has drawn a new version.
    @ObservationIgnored private var returnTo: Int?

    init() {
        page = WalledPage(scripts: [
            SlidesScripts.charts, SlidesScripts.stage { [weak self] in self?.hear($0) },
        ])
    }

    /// Goes to a slide, once the page is open.
    func show(_ slide: Int) async {
        guard await page.opened() else { return }
        _ = try? await page.call("show", of: "stage", with: String(slide))
    }

    /// The text of the page is about to change, so the first word of the new
    /// one is no turn of the owner's.
    func willShowAnew() {
        returnTo = turned?.slide ?? returnTo
    }

    private func hear(_ said: String) {
        guard let turned = SlidesTurned(said) else { return }
        self.turned = turned
        guard let back = returnTo else { return }
        returnTo = nil
        if back != turned.slide { Task { await show(back) } }
    }
}

/// Slides beside their chat.
struct SlidesView: View {
    let html: String
    let shown: SlidesShown

    var body: some View {
        WalledPageView(html: html, page: shown.page)
            .onChange(of: html) { shown.willShowAnew() }
    }
}

/// Which slide is shown, and the button that presents them.
struct SlidesHead: View {
    let html: String
    let shown: SlidesShown
    @State private var presenting: Presenting?

    var body: some View {
        if let turned = shown.turned {
            Phrase(SlidesWords.place(turned), .chatDetailText)
            Button {
                // A second press before the screen is covered starts nothing.
                guard presenting == nil else { return }
                presenting = Presenting(html, startingAt: turned.slide) { last in
                    presenting = nil
                    Task { await shown.show(last) }
                }
            } label: {
                Text(verbatim: SlidesWords.present.text)
            }
            .buttonStyle(.canvas(.line, height: .small))
        }
    }
}

/// Slides over the whole screen, until Escape is pressed.
@MainActor final class Presenting {
    let window: PresentingWindow
    let slides = SlidesShown()
    /// Keeps the screen from going dark while someone talks.
    private let awake = ProcessInfo.processInfo.beginActivity(
        options: [.userInitiated, .idleDisplaySleepDisabled], reason: "Presenting slides")

    /// The screen the app is on.
    static var screen: CGRect { (NSApp.keyWindow?.screen ?? NSScreen.main)?.frame ?? .zero }

    /// Shows the slides over `area`. `ended` is given the slide that was shown
    /// last.
    init(
        _ html: String, startingAt slide: Int, over area: CGRect = screen,
        ended: @escaping @MainActor (Int) -> Void
    ) {
        window = PresentingWindow(
            contentRect: area, styleMask: [.borderless], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.backgroundColor = .black
        // Over the menu bar and the Dock.
        window.level = NSWindow.Level(rawValue: NSWindow.Level.mainMenu.rawValue + 1)
        // Holds itself until the end: the slides stay up, and can be ended,
        // also when their chat goes from the window behind them.
        window.ends = {
            self.close()
            ended(self.slides.turned?.slide ?? slide)
        }
        Task { await start(html, at: slide) }
    }

    /// Covers the screen only once the slide is there, so a page that can't
    /// be shown never does.
    private func start(_ html: String, at slide: Int) async {
        await slides.page.show(html)
        window.contentView = slides.page.view
        guard await slides.page.opened() else { return window.ends() }
        do { _ = try await slides.page.call("present", of: "stage") } catch {
            return window.ends()
        }
        await slides.show(slide)
        window.makeKeyAndOrderFront(nil)
        window.makeFirstResponder(slides.page.view)
        NSCursor.setHiddenUntilMouseMoves(true)
    }

    private func close() {
        window.ends = {}
        window.orderOut(nil)
        window.contentView = nil
        slides.page.close()
        ProcessInfo.processInfo.endActivity(awake)
    }
}

/// A window with no frame, which still takes the keys. It takes Escape before
/// the page does: a page that is busy for good would never give it back.
@MainActor final class PresentingWindow: NSWindow {
    var ends: @MainActor () -> Void = {}

    override var canBecomeKey: Bool { true }

    override func sendEvent(_ event: NSEvent) {
        if event.type == .keyDown, event.keyCode == Self.escape { return ends() }
        super.sendEvent(event)
    }

    private static let escape: UInt16 = 53
}
