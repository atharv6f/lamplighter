// Pictures of artifacts' pages, for their cards. A card shows a picture and
// not the page: a list with many cards doesn't keep many web views. A page a
// model wrote draws itself with its own code, so on the page of all artifacts
// that code runs, out of sight and with no way to save, until the picture is
// taken. In a chat it doesn't run at all.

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
        PictureSize(width: 364, height: 148, pageWidth: type == .slides ? 1920 : 960)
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
    /// The pages that ran out of time, by the hash of their text. They are
    /// not tried again, since each try would hold up the others as long.
    private var tooSlow: Set<Int> = []
    private let timeLimit: Duration
    /// The turn of the card that asked last.
    private var last: Task<Void, Never>?

    /// A page can take for good to draw, so its picture waits no longer than
    /// the limit.
    init(timeLimit: Duration = .seconds(5)) {
        self.timeLimit = timeLimit
        taken.countLimit = 100
    }

    /// The start of the page as it looks once loaded, or nil when no picture
    /// could be taken. None of the page's own code runs.
    func picture(of html: String, _ size: PictureSize) async -> NSImage? {
        await picture(of: html, size, named: name(html, size)) { limit in
            let page = WalledPage(pageRuns: false)
            return PageShot(page) {
                await page.open(html)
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
        let name = name(html, size) + mark
        return await picture(of: html, size, named: name) { limit in
            let page = LoadedPage(
                html, of: shown.artifact.id, version: shown.version, in: shown.rowsSheet,
                loader: loader, acts: nil, timeLimit: .seconds(2))
            return PageShot(page.walled) {
                await page.opensOutOfSight(size: size.page, within: limit)
            }
        }
    }

    /// Whether the page's picture is there already.
    func has(_ html: String, _ size: PictureSize) -> Bool {
        taken.object(forKey: name(html, size) as NSString) != nil
    }

    private func name(_ html: String, _ size: PictureSize) -> String {
        "\(size.width) \(size.height) \(size.pageWidth) " + html
    }

    /// One page is drawn at a time, and none for a card that is gone when its
    /// turn comes.
    private func picture(
        of html: String, _ size: PictureSize, named name: String,
        by shot: @escaping @MainActor (Duration) -> PageShot
    ) async -> NSImage? {
        let name = name as NSString
        if let known = taken.object(forKey: name) { return known }
        let before = last
        let turn = Task {
            await before?.value
            guard !Task.isCancelled, !tooSlow.contains(html.hashValue),
                taken.object(forKey: name) == nil
            else { return }
            if let picture = await take(shot(timeLimit), of: html, width: size.width) {
                taken.setObject(picture, forKey: name)
            }
        }
        last = turn
        await withTaskCancellationHandler {
            await turn.value
        } onCancel: {
            turn.cancel()
        }
        return taken.object(forKey: name)
    }

    private func take(_ shot: PageShot, of html: String, width: CGFloat) async -> NSImage? {
        let limit = timeLimit
        let timer = Task {
            try? await Task.sleep(for: limit)
            guard !Task.isCancelled else { return }
            tooSlow.insert(html.hashValue)
            shot.end(with: nil)
        }
        defer { timer.cancel() }
        return await shot.take(width: width)
    }
}

/// One picture being taken. Its page is in no window, so it can't take the
/// keyboard, and it is gone once the picture is there or the time is up.
@MainActor private final class PageShot {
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
