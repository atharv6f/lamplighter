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
    /// The slide that is shown, counted from 1, and how many there are. Nil
    /// until the page has drawn them.
    private(set) var place: (slide: Int, count: Int)?

    @ObservationIgnored private(set) var page = WalledPage()
    @ObservationIgnored private let ends: @MainActor () -> Void
    /// The slide to go back to once the page has drawn a new version.
    @ObservationIgnored private var returnTo: Int?

    /// `ends` is called when Escape is pressed while presenting.
    init(startingAt slide: Int? = nil, ends: @escaping @MainActor () -> Void = {}) {
        self.ends = ends
        returnTo = slide
        page = WalledPage(scripts: [
            SlidesScripts.charts, SlidesScripts.stage { [weak self] in self?.hear($0) },
        ])
    }

    /// Goes to a slide.
    func show(_ slide: Int) {
        Task { _ = try? await page.call("show", of: "stage", with: String(slide)) }
    }

    /// The text of the page is about to change, so the first word of the new
    /// one is no turn of the owner's.
    func willShowAnew() {
        returnTo = place?.slide ?? returnTo
    }

    private func hear(_ said: String) {
        switch SlidesTurned(said) {
        case .shows(let slide, let count):
            place = (slide, count)
            if let back = returnTo {
                returnTo = nil
                if back != slide { show(back) }
            }
        case .ends: ends()
        case nil: break
        }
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
        if let place = shown.place {
            Phrase(SlidesWords.place(place.slide, of: place.count), .chatDetailText)
            Button {
                presenting = Presenting(html, startingAt: place.slide) { last in
                    presenting = nil
                    shown.show(last)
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
    private(set) var slides = SlidesShown()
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
            contentRect: area, styleMask: [.borderless], backing: .buffered,
            defer: false)
        window.isReleasedWhenClosed = false
        window.backgroundColor = .black
        // Over the menu bar and the Dock.
        window.level = .mainMenu + 1
        // Holds itself until the end: the slides stay up, and can be ended,
        // also when their chat goes from the window behind them.
        window.ends = {
            self.close()
            ended(self.slides.place?.slide ?? slide)
        }
        slides = SlidesShown(startingAt: slide) { [weak window] in window?.ends() }
        let page = slides.page
        Task {
            await page.show(html)
            guard let view = page.view else { return window.ends() }
            window.contentView = view
            window.makeKeyAndOrderFront(nil)
            window.makeFirstResponder(view)
            NSCursor.setHiddenUntilMouseMoves(true)
            while page.state == .opening {
                guard (try? await Task.sleep(for: .milliseconds(20))) != nil else { return }
            }
            guard page.state == .open else { return window.ends() }
            _ = try? await page.call("present", of: "stage")
        }
    }

    private func close() {
        window.ends = {}
        window.orderOut(nil)
        window.contentView = nil
        ProcessInfo.processInfo.endActivity(awake)
    }
}

/// A window with no frame, which still takes the keys. Escape ends it also
/// when its page no longer answers.
@MainActor final class PresentingWindow: NSWindow {
    var ends: @MainActor () -> Void = {}

    override var canBecomeKey: Bool { true }
    override func cancelOperation(_ sender: Any?) { ends() }
}
