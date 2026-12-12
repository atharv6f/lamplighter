// The trial app's walker: it reads a walk, takes each step on the trial
// copy, saves a picture of the app's own window after each into
// `build/live/`, and quits. It is the one file of the trial app that writes
// files.

import AppKit
import Core
import Foundation
import MacAdapters
import TestKit

/// Walks the routes of one walk file on the trial copy.
@MainActor struct Walker {
    let file: URL
    let shell: TrialShell

    /// Takes every step, with a picture after each, then quits the app. A
    /// walk that cannot be read, or a picture that cannot be saved, is the
    /// walk's own mistake, and the walk stops there.
    func run() async {
        guard let walk = try? Walk(contentsOf: file) else {
            fatalError("The walk named by --walk could not be read")
        }
        let folder = walkPicturesFolder(walkFile: file)
        do {
            try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
            for (index, step) in walk.steps.enumerated() {
                await shell.walk(step)
                await settle()
                let name = walkPictureName(number: index + 1, route: shell.navigation.current)
                try picture().write(to: folder.appendingPathComponent(name))
            }
        } catch {
            fatalError("A picture of the walk could not be saved")
        }
        NSApp.terminate(nil)
    }

    /// Gives the page time to read what it shows and to draw it. A walk is
    /// looked at by eye, so a fixed wait is enough.
    private func settle() async {
        _ = await SystemClock().wait(seconds: 2)
    }

    /// The trial app's window as it is drawn now, as a PNG.
    private func picture() throws -> Data {
        guard let view = NSApp.windows.first(where: \.isVisible)?.contentView,
            let bitmap = view.bitmapImageRepForCachingDisplay(in: view.bounds)
        else { throw CocoaError(.fileWriteUnknown) }
        view.cacheDisplay(in: view.bounds, to: bitmap)
        guard let png = bitmap.representation(using: .png, properties: [:]) else {
            throw CocoaError(.fileWriteUnknown)
        }
        return png
    }
}
