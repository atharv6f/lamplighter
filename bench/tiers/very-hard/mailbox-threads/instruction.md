`/srv/archive/list.mbox` is the archive of a project's mailing list over
two years, in mbox format: about 20,000 messages. Rebuild its threads and
answer ten questions about them.

Use these rules, and no other, such as matching subjects:

- A message is known by its `Message-ID`. The archive holds some messages
  twice. Only the first copy in the file counts, and later copies are
  ignored entirely.
- A message's parent is the message its `In-Reply-To` header names, when
  that message is in the archive. Otherwise it is the last message named
  in its `References` header that is in the archive. Otherwise the message
  has no parent and starts a thread.
- A thread is a message with no parent, its root, and every message whose
  chain of parents leads to it. A message's depth is how many parent steps
  it is from its root, so a root has depth 0.
- A sender is the email address in the `From` header, compared in lower
  case. A time is the `Date` header, converted to UTC.
- When a question has a tie, the answer is the smallest of the tied
  values in plain string order.

Write `answers.json` in the working folder, one JSON object with these
keys. Counts are JSON numbers, and everything else is a string.

1. `messages`: how many messages count.
2. `threads`: how many threads there are.
3. `one_message_threads`: how many threads hold only their root.
4. `largest_thread`: the root's `Message-ID` of the thread with the most
   messages, written with its angle brackets.
5. `largest_thread_senders`: how many different senders wrote in that thread.
6. `longest_thread`: the root's `Message-ID` of the thread with the longest
   time from its earliest message to its latest.
7. `deepest_reply`: the greatest depth of any message.
8. `top_starter`: the sender, in lower case, who started the most threads.
9. `top_outside_replier`: the sender, in lower case, who wrote the most
   messages in threads that someone else started.
10. `busiest_day`: the day with the most messages, as `YYYY-MM-DD` in UTC.
