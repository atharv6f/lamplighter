// The street behind each step of the set-up, moving: the man walks in and the
// lamp catches, once for each scene, and then only the cat's tail goes on. With
// motion reduced, and in a saved picture, each scene is drawn as it ends.

import Core
import Design
import SwiftUI

extension EnvironmentValues {
    /// Whether nothing on the street moves, as in a saved picture.
    @Entry var streetStandsStill = false
}

/// The street, filling the window.
struct StreetView: View {
    let scene: StreetScene
    /// The scene whose motion was begun, and when.
    @State private var played: (scene: StreetScene, began: Date)?
    /// Whether its motion has come to its end.
    @State private var hasEnded = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @Environment(\.streetStandsStill) private var standsStill

    var body: some View {
        ZStack {
            playing { $0.drawBehind(in: $1, size: $2) }
            // The tail moves slowly, so it needs fewer drawings, and only it
            // is drawn again.
            TimelineView(.animation(minimumInterval: 1 / 15, paused: isStill)) { now in
                let lean = isStill ? 0 : StreetMotion.tailLean(at: now.date.timeIntervalSince1970)
                Canvas { context, size in
                    StreetDrawing(scene: scene, motion: .still)
                        .drawTail(leaning: lean, in: context, size: size)
                }
            }
            playing { $0.drawInFront(in: $1, size: $2) }
        }
        .accessibilityHidden(true)
        .task(id: SceneKey(scene: scene)) { await play() }
    }

    /// A part of the street that is drawn anew while the scene's motion runs.
    private func playing(
        _ draw: @escaping (StreetDrawing, GraphicsContext, CGSize) -> Void
    ) -> some View {
        TimelineView(.animation(minimumInterval: 1 / 30, paused: isStill || hasEnded)) { now in
            let motion = motion(at: now.date)
            Canvas { context, size in
                draw(StreetDrawing(scene: scene, motion: motion), context, size)
            }
        }
    }

    private var isStill: Bool { reduceMotion || standsStill }

    /// Where the scene's motion begins: with the man on his way, or with him
    /// there already.
    private var start: Double { scene.walksIn ? 0 : StreetMotion.manIsThere }

    private func motion(at now: Date) -> StreetMotion {
        guard !isStill else { return .still }
        // A new scene is drawn once before its motion begins.
        guard let played, played.scene == scene else { return StreetMotion(at: start) }
        return hasEnded ? .still : StreetMotion(at: start + now.timeIntervalSince(played.began))
    }

    private func play() async {
        hasEnded = false
        played = (scene, Date())
        guard (try? await Task.sleep(for: .seconds(StreetMotion.ends - start))) != nil else {
            return
        }
        hasEnded = true
    }
}

/// Tells one scene from another, for the task that plays it.
private struct SceneKey: Equatable {
    let scene: StreetScene
}

/// A step of the set-up: the street, and what stands on it, placed in the
/// step's own window of 1,000 by 680 at the foot of the real one.
struct StreetStep<Content: View>: View {
    let scene: StreetScene
    @ViewBuilder let content: Content

    var body: some View {
        StreetView(scene: scene)
            .overlay(alignment: .bottom) {
                ZStack(alignment: .topLeading) { content }
                    .frame(
                        width: StreetWindow.size.width, height: StreetWindow.size.height,
                        alignment: .topLeading)
            }
            .clipped()
            .ignoresSafeArea()
    }
}

extension View {
    /// Puts the view's upper left corner at a point of the step's window.
    func onStreet(x: CGFloat, y: CGFloat) -> some View {
        offset(x: x, y: y)
    }
}
