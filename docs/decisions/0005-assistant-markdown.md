# Render Assistant Markdown with React

Use pinned react-markdown and remark-gfm versions for the chat fallback and blocks that take Markdown. CommonMark supplies headings, lists, links, code and dividers. GFM adds tables. The renderer excludes raw HTML and images and limits links to HTTPS, HTTP and same-app paths.

The structured format is optional for existing API clients. Bounded Django REST Framework serializers validate it. The frontend uses the independent Markdown answer when structured validation fails. Conversation history stays in page memory because replies may contain customer information.
