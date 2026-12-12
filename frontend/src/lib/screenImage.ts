/**
 * Image PNG d'un écran dessiné (ToolScreen.html + charte de l'applicatif), pour les documents.
 * La page est mesurée dans un cadre isolé (sans script), puis dessinée dans un SVG <foreignObject> et
 * convertie en PNG : aucun service extérieur. Les polices distantes (@import) sont ignorées : polices du poste.
 */
import { DESIGN_WIDTH } from '@/components/orchestration/ScreenFrame';

/** La charte vise html/body : dans l'image, la page vit dans un bloc .pm-scr qui en tient lieu. */
function scopeCss(css: string): string {
    return css
        .replace(/@import[^;]+;/g, '')
        .replace(/(^|[},\s])(html\s*,\s*body|body\s*,\s*html|html|body)(?=\s*[{,])/g, '$1.pm-scr');
}

async function measure(html: string, css: string): Promise<number> {
    const frame = document.createElement('iframe');
    frame.setAttribute('sandbox', 'allow-same-origin');
    frame.style.cssText = `position:fixed;left:-30000px;top:0;width:${DESIGN_WIDTH}px;height:800px;border:0;`;
    frame.srcdoc = `<!doctype html><html><head><meta charset="utf-8"><style>${css}</style></head><body>${html}</body></html>`;
    document.body.appendChild(frame);
    try {
        await new Promise<void>(resolve => { frame.onload = () => resolve(); setTimeout(resolve, 3000); });
        const doc = frame.contentDocument;
        return Math.max(800, Math.min(4000, doc?.documentElement.scrollHeight || 800));
    } catch {
        return 800;
    } finally {
        frame.remove();
    }
}

export async function screenPng(html: string, css: string | null | undefined, scale = 1.5): Promise<string | null> {
    if (!html) return null;
    const style = css || '';
    const height = await measure(html, style);
    const parsed = new DOMParser().parseFromString(`<div class="pm-scr" style="width:${DESIGN_WIDTH}px;min-height:${height}px">${html}</div>`, 'text/html');
    const root = parsed.body.firstElementChild;
    if (!root) return null;
    const xhtml = new XMLSerializer().serializeToString(root);
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${DESIGN_WIDTH}" height="${height}">`
        + `<foreignObject x="0" y="0" width="100%" height="100%"><div xmlns="http://www.w3.org/1999/xhtml">`
        + `<style><![CDATA[${scopeCss(style).replace(/]]>/g, '')}]]></style>${xhtml}</div></foreignObject></svg>`;
    const img = new Image();
    img.decoding = 'sync';
    const loaded = new Promise<boolean>(resolve => { img.onload = () => resolve(true); img.onerror = () => resolve(false); });
    img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg);
    if (!(await loaded)) return null;
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(DESIGN_WIDTH * scale); canvas.height = Math.round(height * scale);
    const ctx = canvas.getContext('2d');
    if (!ctx) return null;
    ctx.fillStyle = '#ffffff'; ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.scale(scale, scale);
    ctx.drawImage(img, 0, 0);
    try {
        return canvas.toDataURL('image/png');
    } catch {
        return null; // image refusée par le navigateur (ressource externe) : le dossier garde la description et les champs
    }
}
