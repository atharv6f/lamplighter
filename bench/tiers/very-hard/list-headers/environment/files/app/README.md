# mailkit

mailkit is this project's fork of the standard library's `email` package,
kept so that the project can add to it. Use it as you would `email`:

    import mailkit
    from mailkit import policy

    message = mailkit.message_from_string(text, policy=policy.default)
