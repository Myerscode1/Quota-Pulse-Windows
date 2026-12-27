const esbuild=require('esbuild');
esbuild.buildSync({loader:{'.svg':'text'},entryPoints:[__dirname+'/app.jsx'],bundle:true,outfile:__dirname+'/bundle.js',
  nodePaths:require('node:module').globalPaths,jsx:'automatic',platform:'browser',target:'chrome115',
  define:{'process.env.NODE_ENV':'"production"'},minify:true,legalComments:'inline'});

// Compile official styles verbatim. Gallery scripts are never evaluated.
const fs=require('node:fs'), dir=__dirname+'/lucian/'
const read=file=>fs.readFileSync(dir+'original/'+file,'utf8')
const source=['018','299','288','039','416','417','429','433','438'].map(id=>{
 const html=read('lucian-'+id+'.html')
 const notice=html.split('\n')[0].trim()
 if(!fs.readFileSync(dir+id+'.jsx','utf8').startsWith('// '+notice))throw Error('Missing credit '+id)
 return '/* '+notice+' */\n'+html.split('<style>')[1].split('</style>')[0]
})
fs.writeFileSync(__dirname+'/lucian.css',[read('tokens.css'),...source,fs.readFileSync(dir+'layout.css','utf8')].join('\n'))
