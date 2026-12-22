// Run offline with node tests/reelzappy_navigation.cjs. Load the production
// script and simulate the DOM methods it uses, including center hit testing.
const {execFileSync}=require('node:child_process')
const {join}=require('node:path')
const script=execFileSync('python3',['-c','from reelzappy_dom import REELZAPPY_DOM; print(REELZAPPY_DOM)'],
    {cwd:join(__dirname,'..'), encoding:'utf8'})
const evaluate=new Function('document','location','innerHeight','getComputedStyle','stage',
    'return (function(){'+script+'})(stage);')
const probe=stage=>evaluate(document,location,innerHeight,getComputedStyle,stage)

const innerHeight=850;
const assert=require('node:assert/strict')
const location=new URL('https://reelzappy.com/')
const getComputedStyle=()=>({visibility:'visible'})
class Element {
 constructor(tag,innerText,...children){Object.assign(this,{tag,innerText,children,classList:[]});children.forEach(e=>e.parentElement=this)}
 getClientRects(){return [1]}
 getBoundingClientRect(){return this.box || {left:0,top:0,width:30,height:25,right:30}}
 getAttribute(k){return this[k] || null}
 hasAttribute(k){return !!this[k]}
 contains(el){return this===el||this.children.some(c=>c.contains(el))}
 matches(sel){return sel.split(',').some(s=>s==='*'||s===this.tag||this.classList.some(c=>s==='.'+c))}
 closest(sel){return this.matches(sel)?this:this.parentElement?.closest(sel)}
 querySelectorAll(sel){return this.children.flatMap(c=>[...(c.matches(sel)?[c]:[]),...c.querySelectorAll(sel)])}
 querySelector(sel){return this.querySelectorAll(sel)[0]}
}
let btn=t=>new Element('button',t)
let store=btn('Get Coins'), bar=new Element('header','GC 245,000 Get Coins',store)
let x=btn('×'),play=btn('Play Now'),promo=new Element('.app-dialog','Spin Storm Challenge',x,play)
let document=new Element('body','',bar,promo,btn('Accept All'))
document.body=document;promo.box={left:0,right:390,width:390,height:570,top:0}
let top=x
document.elementFromPoint=()=>top
assert.equal(probe('signed-in'),true)
assert.equal(probe('dismiss'),x)
assert.equal(probe('store'),null)
top=play
assert.equal(probe('dismiss'),null)
let second=btn('Close')
document.children.push(new Element('.modal','Special Offer',second))
document.children.at(-1).box=promo.box
top=second
assert.equal(probe('dismiss'),second)
document.children.pop()
top=x
for(let t of ['Daily Login Bonus Special Offer','Unknown','Privacy Not Now','Congratulations Special Offer']){
 promo.innerText=t
 assert.equal(probe('dismiss'),null)
}
promo.innerText='Verify your identity Special Offer'
assert(probe('dismiss').blocked)
document.children=[bar]
top=store
assert.equal(probe('store'),store)
bar.innerText='Get Coins'
assert.equal(probe('signed-in'),false)
bar.innerText='SC 10.00 Get Coins'
let guestBtn=btn('Sign In');guestBtn.parentElement=bar;bar.children.push(guestBtn)
assert.equal(probe('signed-in'),false)
console.log('DOM simulations passed')
bar.children=[store]
bar.innerText='GC 245,000 Get Coins'
let l1=new Element('line',''), l2=new Element('line','')
Object.assign(l1,{x1:'2',x2:'18',y1:'2',y2:'18'})
Object.assign(l2,{x1:'2',x2:'18',y1:'18',y2:'2'})
let svg=new Element('svg','',l1,l2)
let icon=new Element('button','',svg)
icon.box={left:350,right:380,width:30,height:30,top:10}
let storm=new Element('.dialog-modal','Spin Storm Challenge Prize Pool Breakdown How to Participate',icon,play)
storm.box=promo.box
document.children=[storm,btn('Accept All')]
top=icon
assert.equal(probe('signed-in'),false)
assert.equal(probe('dismiss'),icon)
document.children.push(bar)
assert.equal(probe('signed-in'),true)
assert.equal(probe('dismiss'),icon)
top=play
assert.equal(probe('dismiss'),null)
top=icon
storm.innerText='Mystery event'
assert.equal(probe('dismiss'),icon)
storm.innerText='Daily Bonus Special Offer'
assert.equal(probe('dismiss'),null)
storm.innerText='Special Offer'
icon.box.top=350
assert.equal(probe('dismiss'),null)
icon.box.top=10
l2.y2='18'
assert.equal(probe('dismiss'),null)
l2.y2='2'
let dailyBtn=btn('Collect'),title=new Element('h2','Daily Bonus')
let card=new Element('.free-reward-card','Daily Bonus Collect',title,dailyBtn)
let shop=new Element('.free-coin-dialog','Claim Free Rewards',card,btn('Buy Now'))
document.children=[shop,storm]
assert.equal(probe('dismiss'),icon)
assert.equal(probe('collect'),null)
document.children=[shop]
top=dailyBtn
assert.equal(probe('collect'),dailyBtn)
assert.equal(probe('dismiss'),null)
console.log('Storm, obscured lobby, store overlay and Daily Bonus selection passed')
const proceed=btn('PROCEED')
const noticeText='DAILY BONUS Your Daily Bonus is ready! 5,000 GC + Free 0.50 SC Go to the coins store To uncover and collect your reward! PROCEED'
const reminder=new Element('.app-dialog',noticeText,icon,proceed)
reminder.box=storm.box
const cookies=btn('Accept All')
document.children=[bar,reminder,cookies]
top=icon
assert.equal(probe('signed-in'),true)
assert.equal(probe('dismiss'),icon)
assert.equal(probe('daily').notice,true)
assert.equal(probe('collect'),null)
assert.deepEqual(probe('receipts'),[])
for(top of [proceed,cookies,store]){
 assert.equal(probe('dismiss'),null)
 assert.equal(probe('store'),null)
}
top=icon
for(const extra of ['Congratulations','Already claimed','Checkout','Verify your age','Successfully claimed']){
 reminder.innerText=noticeText+' '+extra
 assert(![icon,proceed].includes(probe('dismiss')))
}
reminder.innerText=noticeText
const duplicate=btn('GET COINS')
document.children=[bar,duplicate,cookies]
document.elementFromPoint=(x,y)=>x===115?duplicate:store
duplicate.box={left:100,width:30,top:40,height:30,right:130}
assert.equal(probe('store'),store)
bar.children.push(duplicate)
duplicate.parentElement=bar
assert.equal(probe('store'),null)
bar.children.pop()
document.children=[bar,cookies]
assert.equal(probe('store'),store)
const google=btn('Collect')
let socialCard=new Element('.free-reward-card','Google Grab Collect',new Element('h2','Google Grab'),google)
shop.children.push(socialCard)
socialCard.parentElement=shop
document.children=[bar,shop,cookies]
document.elementFromPoint=()=>dailyBtn
assert.equal(probe('collect'),dailyBtn)
card.innerText='Daily Bonus Available in 04:00:00'
assert.equal(probe('collect'),null)
assert.equal(probe('daily').locked,true)
card.innerText='Daily Bonus Collect'
dailyBtn['aria-label']='Buy Now'
assert.equal(probe('collect'),null)
delete dailyBtn['aria-label']
const page=new Element('main','Coin Store',new Element('h1','Coin Store'),card,socialCard)
document.children=[page]
assert.equal(probe('collect'),dailyBtn)
console.log('Reminder, Proceed exclusion, cookie consent exclusion, ranking, timer, purchase and store page checks passed')

// Plain-text portal, no ARIA role, heading tags, or store class. The paid
// packs and social tile deliberately share the reward button's styling.
const make=(tag,copy,...children)=>new Element(tag,copy,...children)
const label=t=>make('p',t)
const shared=t=>Object.assign(btn(t),{classList:['coin-store-collect-button']})
const dailyCollect=shared('COLLECT')
const socialCollect=shared('COLLECT')
const more=btn('SEE MORE')
const tileTitle=label('Daily Bonus')
const row=make('.coin-store-serial-daily-bonus-button-row','COLLECT SEE MORE',dailyCollect,more)
const tile=make('.coin-store-free-rewards-row-item','Daily Bonus DAY 1 5,000 0.50 COLLECT SEE MORE',tileTitle,label('DAY 1'),row)
const socialIcon=make('img','')
socialIcon.src='images/facebook.svg'
const socialTile=make('.coin-store-free-rewards-row-item','Connect with Facebook COLLECT',socialIcon,socialCollect)
const lane=make('section','CLAIM FREE REWARDS',label('CLAIM FREE REWARDS'),socialTile,tile)
const purchase=shared('$39.99')
const shell=make('section','COIN STORE SPECIAL OFFERS CLAIM FREE REWARDS PURCHASE STORE PACKS',
    label('COIN STORE'),label('SPECIAL OFFERS'),purchase,lane,label('PURCHASE STORE PACKS'))
document.children=[bar,shell,cookies]
document.elementFromPoint=()=>dailyCollect
assert.equal(probe('store'),null)
assert.equal(probe('daily').store,true)
assert.equal(probe('collect'),dailyCollect)
for(const wrong of [more,purchase,socialCollect]){
    document.elementFromPoint=()=>wrong
    assert.equal(probe('collect'),null)
}
lane.children.pop()
assert.equal(probe('collect'),null)
socialTile.innerText='Daily Bonus DAY 1 COLLECT'
socialTile.children.push(Object.assign(label('Daily Bonus'),{parentElement:socialTile}))
assert.equal(probe('collect'),null,'Facebook artwork disqualifies the card')
socialIcon.src='gift.svg'
socialCollect['data-action']='googleGrab'
assert.equal(probe('collect'),null,'social action disqualifies the button')
delete socialCollect['data-action']
lane.children.push(tile)
assert.equal(probe('collect'),null,'two daily cards must not be guessed')
lane.children.splice(1,1)
document.elementFromPoint=()=>dailyCollect
assert.equal(probe('collect'),dailyCollect)
tile['data-sentry-component']='SocialConnectReward'
assert.equal(probe('collect'),null)
delete tile['data-sentry-component']
tileTitle.innerText='Link your account'
tile.innerText='Link your account COLLECT'
assert.equal(probe('collect'),null)
console.log('Store layout, daily ownership, social exclusions and ambiguous cards passed')
tileTitle.innerText='Daily Bonus'
tile.innerText='Daily Bonus DAY 1 COLLECT SEE MORE'
const twin=shared('Collect')
row.children.push(twin)
twin.parentElement=row
assert.equal(probe('collect'),null,'equally supported buttons must not be guessed')
row.children.pop()
dailyCollect['data-provider']='facebook'
assert.equal(probe('collect'),null)
delete dailyCollect['data-provider']
dailyCollect.classList.push('daily-bonus-collect-button')
assert.equal(probe('collect'),dailyCollect)
let focused=false
dailyCollect.scrollIntoView=()=>{focused=true}
assert.equal(probe('focus'),true)
assert.equal(focused,true)
console.log('Candidate ties, provider metadata, legacy selector and scrolling passed')

// The receipt uses currency artwork, without GC or SC text. A Facebook
// banner in the lobby must not change the meaning of the receipt.
location.pathname='/'
const cross=btn('×'), startPlaying=btn('Start Playing')
const receipt=new Element('.app-dialog','DAILY BONUS CONGRATULATIONS! 5,000 + Free 0.50 Have been added to your balance Return tomorrow to collect your Daily Bonus! START PLAYING',cross,startPlaying)
receipt.box={left:0,right:360,width:360,height:320,top:0}
cross.box={left:330,right:355,width:25,height:25,top:5}
document.children=[bar,new Element('div','Follow us on Facebook'),receipt,btn('Accept All')]
document.elementFromPoint=()=>cross
assert.deepEqual(probe('receipts'),['daily-receipt'])
assert.equal(probe('dismiss'),null)
assert.equal(probe('close-receipt'),cross)
document.elementFromPoint=()=>startPlaying
assert.equal(probe('close-receipt'),null)
for(const msg of ['Daily Bonus Congratulations! Return tomorrow to collect your Daily Bonus!',
    'Daily Bonus added to your balance. Return tomorrow!', 'Daily bonus successfully collected']){
    receipt.innerText=msg
    assert.deepEqual(probe('receipts'),['daily-receipt'])
}
document.elementFromPoint=()=>cross
for(const msg of ['Congratulations! You received a free SC bonus','Daily Bonus is ready! Proceed',
    'Daily Bonus not added to your balance. Return tomorrow!',
    'Facebook Daily Bonus Congratulations! Added to your balance','Daily Bonus Congratulations!']){
    receipt.innerText=msg
    assert.deepEqual(probe('receipts'),[])
    assert.equal(probe('close-receipt'),null)
}
console.log('Receipt and scoped close checks passed')

const walletScript=execFileSync('python3',['-c','from sportzino_wallet import REELZAPPY_WALLET_DOM; print(REELZAPPY_WALLET_DOM)'],
    {cwd:join(__dirname,'..'),encoding:'utf8'})
const readWallet=new Function('document','location','getComputedStyle',walletScript)
const observe=()=>readWallet(document,location,getComputedStyle)
const scTab=btn('SC'),gcTab=btn('GC'),counter=new Element('output','GC 250,000')
const switcher=new Element('[role="tablist"]','GC SC GC 250,000',gcTab,scTab,counter)
const header=new Element('header','GC 250,000 Get Coins',switcher,btn('Get Coins'))
document.children=[header,receipt]
gcTab['aria-pressed']='true'
scTab['aria-pressed']='false'
document.elementFromPoint=()=>scTab
assert.equal(observe().switchable,null)
document.children=[header,new Element('div','Free SC 0.50')]
assert.equal(observe().switchable,scTab)
gcTab['aria-pressed']='false'
scTab['aria-pressed']='true'
document.elementFromPoint=()=>gcTab
assert.equal(observe().state,'fallback','stale GC total')
counter.innerText='SC 1,234.50'
assert.equal(observe().amount,1234.50)
assert.equal(observe().switchable,gcTab)
counter.innerText='SC 0.00'
assert.equal(observe().amount,0)
switcher.children.push(new Element('span','SC 12.50'))
assert.equal(observe().state,'conflict')
document.children=[receipt]
assert.equal(observe().state,'fallback')
console.log('SC/GC display, overlay and conflicting balance checks passed')
document.children=[new Element('header','SC 17.25 Get Coins',new Element('output','SC 17.25'),btn('Get Coins'))]
assert.equal(observe().amount,17.25)
assert.equal(observe().switchable,null)

// RzCurrencySwitch uses one binary toggle, with a separate amount and add button.
const rzNode=(tag,cls,copy,...kids)=>{
    const node=new Element(tag,copy,...kids)
    node.classList.push('rz-currency-switch__'+cls)
    return node
}
const toggle=rzNode('button','toggle','')
const currencyCode=rzNode('span','code','SC')
const total=rzNode('span','amount','50.71',new Element('span','50.71'))
const balance=rzNode('button','balance','SC 50.71',currencyCode,total)
const plus=rzNode('button','add','+')
plus['aria-label']='Get coins'
const nativeGroup=new Element('div','SC 50.71 +',toggle,balance,plus)
const nav=new Element('nav','SC 50.71 + Get Coins',nativeGroup,btn('Get Coins'))
document.children=[nav,btn('Accept All'),new Element('div','Free SC 0.50')]
const mode=sc=>{
    nativeGroup.classList=['rz-currency-switch',sc?'rz-currency-switch--sc':'rz-currency-switch--gc']
    toggle['aria-checked']=String(sc)
    toggle['aria-label']=sc?'Sweeps Coins. Switch to Gold Coins':'Gold Coins. Switch to Sweeps Coins'
    currencyCode.innerText=currencyCode['data-text']=sc?'SC':'GC'
    balance['aria-label']=sc?'Sweeps Coins balance':'Gold Coins balance'
    total.innerText=total.children[0].innerText=sc?'50.71':'250,000'
    balance.innerText=currencyCode.innerText+' '+total.innerText
}
mode(true)
document.elementFromPoint=()=>toggle
assert.equal(observe().amount,50.71)
assert.equal(observe().switchable,toggle)
nativeGroup.children.reverse()
assert.equal(observe().amount,50.71)
total.innerText=''
assert.equal(observe().amount,50.71,'inner amount span')
mode(true)
total.classList=[]
assert.equal(observe().amount,50.71,'renamed amount wrapper')
total.classList=['rz-currency-switch__amount']
toggle['aria-checked']='false'
assert.equal(observe().state,'fallback','transitioning')
mode(false)
assert.equal(observe().amount,null)
assert.equal(observe().switchable,toggle)
document.elementFromPoint=()=>plus
assert.equal(observe().switchable,null)
document.elementFromPoint=()=>toggle
promo.innerText="Spin Storm Challenge"
document.children.push(promo)
assert.equal(observe().switchable,null)
mode(true)
assert.equal(observe().amount,50.71,'passive SC read behind promotion')
assert.equal(observe().switchable,null)
document.children.pop()
const otherGroup=new Element("div","SC 12.00"); otherGroup.classList=["rz-currency-switch"]
document.children.push(new Element("nav","SC 12.00",otherGroup))
assert.equal(observe().state,'conflict')
document.children.pop()
toggle['aria-label']='Get coins'
assert.equal(observe().switchable,null)
mode(true)
document.children.push(new Element('input[type="password"]',''))
assert.equal(observe().state,'protected')
console.log('Native Reel Zappy wallet, amount fallbacks, transitions, overlays and guards passed')
document.children.pop()
nativeGroup.classList=[]
balance.classList=[]
assert.equal(observe().amount,50.71,'recover group and balance from the nested amount')
mode(false)
document.children.push(new Element('.popup','We value your privacy Manage Cookies Accept All'))
assert.equal(observe().switchable,toggle)
document.elementFromPoint=()=>document.children.at(-1)
assert.equal(observe().switchable,null,'cookie banner covering switch')
console.log('Renamed wrappers and nonblocking cookie banner passed')
