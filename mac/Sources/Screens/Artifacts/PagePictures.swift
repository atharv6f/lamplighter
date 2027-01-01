// Pictures of artifacts' pages, for their cards. A card shows a picture and
// not the page: a list with many cards doesn't keep many web views. A page a
// model wrote draws itself with its own code, so on the page of all artifacts
// and on a job's card that code runs, out of sight and with no way to save,
// until the picture is taken. In a chat it doesn't run at all.

import AppKit
import Core
import LinkRecords
import WebKit

/// How large a picture is, and how much of the page it shows.
struct PictureSize: Hashable {
    /// The picture's own size.
    let width: CGFloat
    let height: CGFloat
    /// How wide the page is laid out, before it is made small.
    let pageWidth: CGFloat

    /// On a card in a chat: as beside the chat, or the width of a slide.
    static func inChat(_ type: ArtifactType) -> PictureSize {
        PictureSize(width: 320, height: 112, pageWidth: type == .slides ? 1920 : 960)
    }

    /// On the page of all artifacts: a whole slide, or the start of a page.
    static func inList(_ type: ArtifactType) -> PictureSize {
        type == .slides
            ? PictureSize(width: 320, height: 180, pageWidth: 1920)
            : PictureSize(width: 320, height: 220, pageWidth: 760)
    }

    fileprivate var page: CGSize {
        CGSize(width: pageWidth, height: pageWidth * height / width)
    }
}

/// Takes pictures of pages, behind the same walls as a page that is open.
@MainActor final class PagePictures {
    static let shared = PagePictures()

    /// The pictures taken last, so a card that comes back on the screen
    /// doesn't have its page drawn again.
    private let taken = NSCache<NSString, NSImage>()
    /// How often a page ran out of time, by the hash of its text.
    private var ranOut: [Int: Int] = [:]
    private let timeLimits: [Duration]
    /// The turn of the card that asked last.
    private var last: Task<Void, Never>?

    /// A page can take for good to draw, so its picture waits no longer than
    /// the limit. A busy Mac can be what is slow, and not the page, so there is
    /// a limit for each try. After the last one the page is not tried again,
    /// since each try holds up the others as long.
    init(timeLimits: [Duration] = [.seconds(5), .seconds(15)]) {
        self.timeLimits = timeLimits
        taken.countLimit = 100
    }

    /// The start of the page as it looks once loaded, or nil when no picture
    /// could be taken. None of the page's own code runs.
    func picture(of html: String, _ size: PictureSize) async -> NSImage? {
        await picture(named: name(html, size), width: size.width) { limit in
            let page = WalledPage(pageRuns: false)
            return PageShot(page) {
                await page.open(PageShot.noScrollBars + html)
                page.view?.frame = CGRect(origin: .zero, size: size.page)
                return await page.opened(within: limit)
            }
        }
    }

    /// A page a model wrote as it looks once it has drawn its rows. `mark`
    /// moves with every change of an artifact, since its rows are in another
    /// one.
    func picture(
        ofRunning html: String, _ shown: ShownArtifact, _ size: PictureSize, mark: String,
        loader: ReadLoader
    ) async -> NSImage? {
        await picture(named: name(html, size) + mark, width: size.width) { limit in
            // At the end, since what stands before a page's first line changes
            // how the page is laid out.
            let page = LoadedPage(
                html + PageShot.noScrollBars, of: shown.artifact.id, tab: shown.tab,
                version: shown.version,
                in: shown.rowsSheet, loader: loader, acts: nil, timeLimit: .seconds(2))
            return PageShot(page.walled) {
                await page.opensOutOfSight(size: size.page, within: limit)
            }
        }
    }

    /// Whether the page's picture is there already.
    func has(_ html: String, _ size: PictureSize) -> Bool { has(name(html, size)) }

    private func has(_ name: String) -> Bool { taken.object(forKey: name as NSString) != nil }

    private func name(_ html: String, _ size: PictureSize) -> String {
        "\(size.width) \(size.height) \(size.pageWidth) " + html
    }

    /// One page is drawn at a time, and none for a card that is gone when its
    /// turn comes.
    private func picture(
        named name: String, width: CGFloat, by shot: @escaping @MainActor (Duration) -> PageShot
    ) async -> NSImage? {
        for _ in timeLimits where !has(name) && !Task.isCancelled {
            await takeTurn(name, width, by: shot)
        }
        return taken.object(forKey: name as NSString)
    }

    /// Has the picture taken after those asked for before it.
    private func takeTurn(
        _ name: String, _ width: CGFloat, by shot: @escaping @MainActor (Duration) -> PageShot
    ) async {
        let before = last
        let turn = Task {
            await before?.value
            let tries = ranOut[name.hashValue, default: 0]
            guard !Task.isCancelled, tries < timeLimits.count, !has(name) else { return }
            let limit = timeLimits[tries]
            if let picture = await take(shot(limit), named: name, width: width, within: limit) {
                taken.setObject(picture, forKey: name as NSString)
            }
        }
        last = turn
        await withTaskCancellationHandler {
            await turn.value
        } onCancel: {
            turn.cancel()
        }
    }

    private func take(
        _ shot: PageShot, named name: String, width: CGFloat, within limit: Duration
    ) async -> NSImage? {
        let timer = Task {
            try? await Task.sleep(for: limit)
            guard !Task.isCancelled else { return }
            shot.end(with: nil)
        }
        defer { timer.cancel() }
        let began = ContinuousClock.now
        let picture = await shot.take(width: width)
        // The page's own wait can end a moment before the timer does, so the
        // timer can't be what counts. A page that failed sooner didn't run out.
        if picture == nil, !Task.isCancelled, began.duration(to: .now) >= limit {
            ranOut[name.hashValue, default: 0] += 1
        }
        return picture
    }
}

/// One picture being taken. Its page is in no window, so it can't take the
/// keyboard, and it is gone once the picture is there or the time is up.
@MainActor private final class PageShot {
    /// With a mouse, macOS shows a scroll bar all the time, also in a picture.
    /// Older versions of WebKit know only the second rule, and newer ones leave
    /// it out for a page that sets the width of its bars.
    static let noScrollBars =
        "<style>*{scrollbar-width:none!important}"
        + "::-webkit-scrollbar{display:none!important}</style>"

    private var page: WalledPage?
    /// Opens the page, and says whether it did in time.
    private let opens: @MainActor () async -> Bool
    private var waiting: CheckedContinuation<NSImage?, Never>?

    init(_ page: WalledPage, opens: @escaping @MainActor () async -> Bool) {
        self.page = page
        self.opens = opens
    }

    func take(width: CGFloat) async -> NSImage? {
        // False too when the card is gone, or the time is up.
        guard await opens(), let view = page?.view else {
            end(with: nil)
            return nil
        }
        let settings = WKSnapshotConfiguration()
        settings.snapshotWidth = NSNumber(value: Double(width))
        return await withCheckedContinuation { continuation in
            waiting = continuation
            view.takeSnapshot(with: settings) { [weak self] picture, _ in
                self?.end(with: picture)
            }
        }
    }

    /// Ends with the picture. A later end finds nobody waiting.
    func end(with picture: NSImage?) {
        page?.close()
        page = nil
        waiting?.resume(returning: picture)
        waiting = nil
    }
}
