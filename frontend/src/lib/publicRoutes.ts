// Pages under /p/ are public share links: they work without signing in
export const PUBLIC_PREFIX = "/p/";

export const isPublicPath = (pathname: string) => pathname.startsWith(PUBLIC_PREFIX);
