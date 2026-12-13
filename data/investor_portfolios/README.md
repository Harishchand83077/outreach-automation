# Investor portfolios (owner-curated)

One JSON file per investor, written by hand from a page you read, never scraped by the app.

```json
{
  "investor": "Example Ventures",
  "source_url": "https://example-ventures.example/portfolio",
  "companies": ["startup-one.example", "startup-two.example"]
}
```

`source_url` is required and must be the page that lists the companies; the app shows it beside every
route that uses it. A file without one is ignored. Companies are registrable domains.
