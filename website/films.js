// ABOUTME: Serves single byte ranges so browsers can seek within the two demo films.
// ABOUTME: Preserves asset metadata and streams full responses without buffering them.
export default {
  async fetch(request, env) {
    const asset = await env.ASSETS.fetch(request);
    if (
      asset.status !== 200 ||
      asset.headers.get("content-type") !== "video/mp4"
    )
      return asset;

    const headers = new Headers(asset.headers);
    headers.set("Accept-Ranges", "bytes");
    const complete = () => new Response(asset.body, { headers });
    const range = /^bytes=(\d*)-(\d*)$/i.exec(
      request.headers.get("Range") ?? "",
    );
    const validator = request.headers.get("If-Range");
    if (
      request.method !== "GET" ||
      !range ||
      !(range[1] || range[2]) ||
      (validator && validator !== headers.get("ETag"))
    )
      return complete();

    // The asset binding may supply a stream without a length header.
    const bytes = headers.has("Content-Length")
      ? null
      : await asset.arrayBuffer();
    const size = bytes?.byteLength ?? Number(headers.get("Content-Length"));
    const [, first, last] = range;
    const start = first ? Number(first) : Math.max(0, size - Number(last));
    const end = first && last ? Math.min(Number(last), size - 1) : size - 1;
    if (start > end) {
      if (!bytes) await asset.body.cancel();
      headers.set("Content-Range", `bytes */${size}`);
      headers.delete("Content-Length");
      return new Response(null, { status: 416, headers });
    }

    headers.set("Content-Range", `bytes ${start}-${end}/${size}`);
    headers.set("Content-Length", String(end - start + 1));
    // Only the two short films (under 5 MB each) reach this handler.
    const body =
      start === 0 && end === size - 1
        ? (bytes ?? asset.body)
        : (bytes ?? (await asset.arrayBuffer())).slice(start, end + 1);
    return new Response(body, { status: 206, headers });
  },
};
