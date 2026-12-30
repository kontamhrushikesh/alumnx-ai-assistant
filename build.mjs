import {build} from 'esbuild'
import {mkdir, copyFile} from 'node:fs/promises'

await mkdir('dist',{recursive:true})
await build({
  entryPoints: ['frontend/app.jsx'], bundle: true, outfile: 'dist/app.js',
  target: 'es2022', minify: true, legalComments: 'eof',
  define: {'process.env.NODE_ENV': '"production"'},
  external: ['/doodles.svg'],
  logLevel: 'info'
})
for (const asset of ['index.html','doodles.svg','assistant.svg','logo.svg'])
  await copyFile('frontend/' + asset, 'dist/' + asset)
await copyFile('examples/fictional-resume.docx', 'dist/fictional-resume.docx')
