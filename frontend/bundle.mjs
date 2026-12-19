import { build } from 'esbuild';
import { transformFileAsync } from '@babel/core';
import linker from '@angular/compiler-cli/linker/babel';
import { copyFile } from 'node:fs/promises';

await build({
  entryPoints: ['build/main.js'],
  bundle: true,
  minify: true,
  define: {ngDevMode: 'false'},
  outfile: 'dist/main.js',
  plugins: [{
    name: 'angular-linker',
    setup(builder) {
      builder.onLoad({filter: /\.mjs$/}, async ({path}) => {
        const result = await transformFileAsync(path, {plugins: [linker]});
        return {contents: result.code};
      });
    }
  }]
});
await copyFile('style.css', 'dist/style.css');
await copyFile('mark.svg', 'dist/mark.svg');
