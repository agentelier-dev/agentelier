# Agentelier website

The site uses Vite and Motion. Use Node.js 24 and the pnpm version pinned in [package.json](package.json). Two MP4 routes use a small Worker to support browser byte ranges. Run these commands from `website/`.

## Develop and build

```sh
pnpm install --frozen-lockfile
pnpm dev
```

Stop the development server when you’re ready to check the release build.

```sh
node --test films.test.js
pnpm build
pnpm preview
```

Check the page at mobile and desktop widths. Verify that **Copy prompt** matches the one-line install prompt in the [README](../README.md), that the URL serves [install.md](public/install.md) and that manual setup opens the guide. Test keyboard controls, reduced motion and each video. The deploy script publishes `films.js` and the contents of `dist/`, so rebuild after any changes.

### Playback checks

1. In Chrome and WebKit, load `/#films` and `/?film=handover#films`. Each should show its own poster and example link. Click or tap the middle of the poster before touching the native controls.
2. At 667 × 375, choose **Watch demo** from the top of the page. Check the entire frame scrolls into view and switching films pauses the other video.
3. Enable English captions, seek, then let each film end. Focus the poster and press Space to replay. Blocking an MP4 request should reveal a direct link to the film.

## Deploy to Cloudflare

Use the [Cloudflare CLI](https://developers.cloudflare.com/cf/) (`cf`) signed in to the account that owns the domain. The script uses the v0 build output format supported by `cf` 1.0.0-beta.12. Set `CLOUDFLARE_ACCOUNT_ID` in your shell to the target account ID. Keep credentials and account configuration out of the repository.

First, validate the built assets locally.

```sh
./deploy.sh --dry-run
```

The dry run checks packaging without uploading. Confirm the CLI finds the assets and finishes successfully. Its count includes subdirectories. Each run creates a clean staging directory inside the ignored `.cloudflare/` folder and removes it on exit.

To publish the current build to **agentelier.dev** and **www.agentelier.dev**, run the production command. This deploys the Worker named `agentelier` and applies both custom domains.

```sh
./deploy.sh --production
```

Open [the live site](https://agentelier.dev) and [the www domain](https://www.agentelier.dev) over HTTPS. Confirm they show the expected release and videos play from the deployed site.

## Assets

The [design notes](../DESIGN.md) describe the brand kit and illustration. The two silent, captioned films illustrate the [coding examples](../examples) with condensed conversations. Each MP4 has a same-name WebP poster and English WebVTT track.

Outfit is distributed under the SIL Open Font License. Provider glyphs are from [Lobe Icons](https://github.com/lobehub/lobe-icons) under MIT. The [license files](public/licenses) ship alongside the site. Product names and trademarks belong to their owners. Agentelier is an independent project.
