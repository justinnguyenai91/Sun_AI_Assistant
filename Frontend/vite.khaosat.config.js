// Build rieng giao dien khao sat (B46) — KHONG dung chung voi build sun_frontend (vite.config.js / dist).
//   npm run build:khaosat   -> Frontend/dist-khaosat/index.html (+ assets/), duong dan tuong doi (base './')
//   npx vite --config vite.khaosat.config.js   -> dev, API chuyen tiep toi Khaosat/api.py o :18082
import { fileURLToPath } from 'node:url'
import { resolve } from 'node:path'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const here = fileURLToPath(new URL('.', import.meta.url))
const api = 'http://localhost:18082'

export default defineConfig({
  plugins: [react()],
  root: resolve(here, 'src/khaosat'),
  // tuong doi: B47 mount o goc hay sau reverse proxy /khaosat/ deu chay
  base: './',
  // khong co public/ rieng: khong keo favicon / tai san cua sun_frontend sang
  publicDir: false,
  build: {
    outDir: resolve(here, 'dist-khaosat'),
    // outDir nam ngoai root -> vite doi khai bao ro moi don ban build cu cua chinh no
    emptyOutDir: true,
  },
  server: {
    proxy: {
      '/danh-muc': api,
      '/cau-hoi': api,
      '/nguoi-tra-loi': api,
      '/tra-loi': api,
      '/health': api,
    },
  },
})
