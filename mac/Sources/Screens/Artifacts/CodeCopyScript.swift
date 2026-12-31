// The app's own script that puts "Copy" on every block of code in a document,
// as a chat has it.

import AppKit
import Core
import Words

/// The app's own script that puts "Copy" on every block of code in a document.
@MainActor enum CodeCopyScript {
    /// Its name.
    static let name = "copies"

    /// The script, with this Mac's clipboard at its other end.
    static func script(
        copy: @escaping @MainActor (String) -> Bool = {
            copyForThisMacOnly($0, to: NSPasteboard.general)
        }
    ) -> PageScript {
        PageScript(name: name, source: source) { code in
            if copy(SeenWords.code(code)) { announce(TextWords.copied) }
        }
    }

    // The buttons stand beside the document and not in it: what stands in it is
    // what is saved, and what a comment is about. So each is laid over its
    // block, which leaves a line free for it, and follows it when the page
    // changes. `mousedown` leaves the caret where it is.
    /// The script. It says the code whose button was pressed.
    static let source = #"""
        const words = {copy: '\#(TextWords.copy.text)', copied: '\#(TextWords.copied.text)',
            name: '\#(TextWords.copyTheCode.text)'}
        const buttons = new Map()
        const place = () => {
            const blocks = new Set(document.querySelectorAll('main pre'))
            for (const [block, button] of buttons)
                if (!blocks.has(block)) { button.remove(); buttons.delete(block) }
            for (const block of blocks) {
                if (!buttons.has(block)) buttons.set(block, made(block))
                const at = block.getBoundingClientRect(), button = buttons.get(block)
                button.style.top = `${at.top + scrollY + 6}px`
                button.style.left = `${at.right + scrollX - 8}px`
            }
        }
        const made = block => {
            const button = document.createElement('button')
            let back = null
            button.textContent = words.copy
            button.setAttribute('aria-label', words.name)
            const copy = event => {
                if (!event.isTrusted) return
                event.preventDefault()
                // The code as it is seen: a line typed in it is a `br`.
                say(block.innerText.trimEnd())
                button.textContent = words.copied
                clearTimeout(back)
                back = setTimeout(() => { button.textContent = words.copy }, 2000)
            }
            button.addEventListener('mousedown', event => { if (!event.button) copy(event) })
            button.addEventListener('keydown', event => {
                if (event.key === ' ' || event.key === 'Enter') copy(event)
            })
            document.body.append(button)
            return button
        }
        addEventListener('DOMContentLoaded', () => {
            const main = document.querySelector('main')
            if (!main) return
            const look = document.createElement('style')
            look.textContent = `
                main pre { padding-top: 34px }
                body > button { position: absolute; transform: translateX(-100%); margin: 0;
                    padding: 3px 8px; border: 0; border-radius: 6px; background: none;
                    color: var(--quiet); font: 12px -apple-system, sans-serif; cursor: pointer }
                body > button:is(:hover, :focus-visible) { color: var(--text);
                    background: color-mix(in srgb, var(--text) 8%, transparent) }`
            document.head.append(look)
            // Another width moves the blocks, and so does a line typed above them.
            new ResizeObserver(place).observe(main)
            new MutationObserver(place).observe(main, {childList: true, subtree: true})
            place()
        })
        return {}
        """#
}
