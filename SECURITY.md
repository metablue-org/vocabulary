# Security Policy

## Reporting a vulnerability

Please don't open a public issue for security problems. Report them privately through GitHub's **"Report a vulnerability"** button on the repository's Security tab. You will get a reply within 7 days.

## What counts as a security issue here

- **Fake or unsafe headings:** a way for the build or search to return an identifier that isn't in the source files, or a deleted heading as if it were current.
- **Malicious source files:** a crafted MARCXML or bulk file that makes the build run code, read or write outside its folders, or exhaust memory.
- **Unsafe queries:** search input that breaks out of the full-text query and changes what the database does.
- Ordinary software vulnerabilities in the code or its development tools.

## Supported versions

Only the latest version gets security fixes during early development.
