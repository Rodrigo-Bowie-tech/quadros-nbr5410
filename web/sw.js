// Service worker: guarda o site inteiro no aparelho para o app abrir sem internet.
// Modelo: web/construir.py troca a lista abaixo por {caminho: SHA-256} e grava docs/sw.js.
const ARQUIVOS = {/*ARQUIVOS*/};

const CACHE = "quadros-arquivos";
const RAIZ = self.registration.scope;
const SIMULTANEOS = 6;
// a chave leva o hash: numa versão nova só se baixa o que mudou, e a versão em uso continua inteira até a troca
const chave = (caminho) => new URL(`${caminho}?v=${ARQUIVOS[caminho]}`, RAIZ).href;

async function sha256(dados) {
  const resumo = new Uint8Array(await crypto.subtle.digest("SHA-256", dados));
  return Array.from(resumo, (b) => b.toString(16).padStart(2, "0")).join("");
}

async function avisar(mensagem) {
  for (const c of await self.clients.matchAll({ includeUncontrolled: true, type: "window" })) c.postMessage(mensagem);
}

async function baixar(cache, caminho) {
  if (await cache.match(chave(caminho))) return;
  // no-cache: aproveita o que o navegador já baixou, mas confirma com o servidor que é a versão atual
  const resposta = await fetch(new URL(caminho, RAIZ), { cache: "no-cache" });
  if (!resposta.ok) throw new Error(`${caminho}: HTTP ${resposta.status}`);
  if (await sha256(await resposta.clone().arrayBuffer()) !== ARQUIVOS[caminho]) {
    throw new Error(`${caminho}: conteúdo diferente do esperado (publicação em andamento?)`);
  }
  await cache.put(chave(caminho), resposta);
}

async function instalar() {
  const cache = await caches.open(CACHE);
  const fila = Object.keys(ARQUIVOS);
  const total = fila.length;
  let feitos = 0;
  const trabalhar = async () => {
    for (let caminho; (caminho = fila.shift()) !== undefined;) {
      await baixar(cache, caminho);
      feitos += 1;
      if (feitos % 10 === 0) await avisar({ tipo: "progresso", feitos, total });
    }
  };
  // se um falhar, a instalação falha e é refeita na próxima abertura, sem baixar de novo o que já entrou
  await Promise.all(Array.from({ length: SIMULTANEOS }, trabalhar));
}

async function limpar() {
  const cache = await caches.open(CACHE);
  const atuais = new Set(Object.keys(ARQUIVOS).map(chave));
  for (const pedido of await cache.keys()) if (!atuais.has(pedido.url)) await cache.delete(pedido);
}

async function responder(pedido, caminho) {
  const cache = await caches.open(CACHE);
  return (await cache.match(chave(caminho))) ?? fetch(pedido);
}

self.addEventListener("install", (e) => e.waitUntil(instalar()));
self.addEventListener("activate", (e) => e.waitUntil(limpar()));
self.addEventListener("message", (e) => { if (e.data === "atualizar") self.skipWaiting(); });
self.addEventListener("fetch", (e) => {
  if (e.request.method !== "GET") return;
  const url = new URL(e.request.url);
  const raiz = new URL(RAIZ);
  if (url.origin !== raiz.origin || !url.pathname.startsWith(raiz.pathname)) return;
  const caminho = url.pathname.slice(raiz.pathname.length) || "index.html";
  if (Object.hasOwn(ARQUIVOS, caminho)) e.respondWith(responder(e.request, caminho));
});
