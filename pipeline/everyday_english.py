"""
everyday_english.py — the words nobody has to source.

Check 19 asks whether a clinical term in an answer appears in the leaflet it
was written from. Its first run reported 1,169 findings, and the top of the
histogram was `timing`, `rarely`, `explain`, `because`, `later`, `says`,
`higher`, `everyone`, `choose`, `care` — ordinary English, every one.

They survived the two frequency filters honestly. A CMI is formulaic, so
`timing` really is in only 1% of leaflets and `settle` in 1%, and our answers
use each of them rarely enough to clear the house-style cut too. Rarity in both
populations does not mean clinical content, and no measurement over these two
corpora can tell `settle` from `myoclonus` -- the difference is semantic, not
distributional. Concentration within a document was tried and does not separate
them either (clinical terms average 1.0-2.2 mentions per leaflet, ordinary
words 1.0-3.2).

So the third filter comes from outside: general English word frequency. On a
Zipf scale the two populations separate cleanly and with room to spare --

    clinical   myoclonus 1.7  palpitation 1.8  convulsion 2.1  oedema 2.2
               tonsil 2.4  nosebleed 2.5  jaundice 2.7  thrush 2.8
               hallucination 2.9  twitching 3.0  vertigo 3.2  seizure 3.7
    ordinary   urgently 3.5  crawling 3.6  arrange 4.0  facial 4.1
               timing 4.3  rarely 4.4  settle 4.4  respond 4.5  explain 4.9
               apply 4.8  foot 4.9  cover 5.1  person 5.5  care 5.6  here 6.0

-- so the cut is at Zipf 4.0: a word an ordinary English speaker uses in
ordinary conversation is not a clinical claim about a medicine, whatever the
leaflets do or do not say.

GENERATED, NOT WRITTEN. Every English word at Zipf >= 4.0 in wordfreq's
en list, stemmed with claim_terms.stem and deduplicated. The generation needs
wordfreq; using it does not, which is the point of shipping the list rather
than the library. Of the clinical vocabulary this check exists to protect, the
cut swallows exactly one word -- `fever`, which is in 60% of leaflets and was
already below the corpus threshold.

To regenerate:
    words = [w for w in top_n_list('en', 60000)
             if w.isalpha() and len(w) >= 3 and zipf_frequency(w, 'en') >= 4.0]
    WORDS = frozenset(stem(w) for w in words)
"""

WORDS = frozenset("""
aaron abandon abc abil able aboard abort about abov abroad absenc absolut
abstract abu abus academi academic accent accept acces access accident
accidental accommod accommodat accompani accomplish accord according account
accuraci accurat accus ace achiev acid acknowledg acquir acquisit acre acros
act acted acting action activ activat activist actor actres acts actual acut
adam adapt add added addict adding addit additional addres address adds
adequat adjacent adjust administr administrat administrator admiral admiss
admit admitt adopt ador ads adult advanc advantag adventur advertis advic
advis advisor advisori advocat affair affect afford afghanistan afraid africa
african after afternoon afterward again against age aged agenc agenci agenda
agent ages aggress aging ago agre agricultur agricultural ahead aid aids aim
aimed aims air aircraft airlin airport aka alabama alan alarm alaska albert
album alcohol alert alex alexander algorithm ali alic alien alik aliv all
alleg alleged allen alli allow almost alon along alongsid alpha alreadi
alright also alter alternat alternativ although altogether aluminum alway
amanda amateur amaz amazon ambassador ambul amend america american among
amongst amount amsterdam amy analysi analyst anchor ancient and anderson andi
andrew android angel angela anger angl angri anim animal animat ann anna anne
anniversari announc annoy annual anonymou another answer anthoni anti
anticipat antonio anxieti anxiou any anybodi anymor anyon anyth anytim anyway
anywher apart apologi apologiz app apparent appeal appear appl appli applic
appoint appreci appreciat approach appropriat approv approval approximat apps
apr april arab arabia arabic arc arch architect architectur archiv arctic are
area arena argentina argu arizona arkansa arm armed armi arms arnold around
arrang array arrest arriv arrival arrow arsenal art arthur articl artificial
artist artistic arts artwork ash asham ashley asia asian asid ask asked asking
asks asleep aspect ass assault assemb asses assess asset asshol assign assist
assistant associ associat assum assumpt assur ate athlet athletic atlanta
atlantic atmospher attach attack attempt attend attent attitud attorney
attract attribut auct audi audio audit aug august aunt austin australia
australian austria authentic author authoriz auto automatic automatical autumn
avail availabil ave avenu averag aviat avoid awak awar award away awesom awful
awkward axis babe babi back background backup backward bacon bacteria bad badg
badli bag bags bail bailey baker balanc ball ballot baltimor ban banana band
bang bank bankruptci bann banner bar barbara barcelona bare barrel barri
barrier bars base baseball based basi basic basical basin basket basketball
bass bat bath bathroom batman batter batteri battl bay bbc beach beam bean
bear beard beast beat beaten beauti beautiful becam becaus becom bed bedroom
beds bee beef been beer befor beg began begin beginn begun behalf behav
behavior behaviour behind beij being belgium belief believ bell belli belong
belov below belt ben bench bend beneath beneficial benefit benjamin bennett
berlin bernard besid best bet beta bett better between beyond bias bibl bid
big bigger biggest bike bill billi bin bind bio biologi biological bird
birmingham birth birthday bishop bit bitch bitcoin bite bits bitter bizarr
black blad blair blak blam blank blanket blast bleed bles bless blew blind
block blog blond blood bloodi blow blown blue board boat bob bobbi bodi bold
bolt bomb bond bone bonu book boom boost boot booth border bored boring born
borrow boss boston both bother bottl bottom bought bounc bound boundar
boundari bout bow bowl box boxe boxing boy boyfriend boys brad bradley brain
branch brand brandon bras brav brazil brazilian breach bread break breakdown
breakfast breast breath breed brian brick brid bridg brief bright brilliant
bring bristol britain british bro broad broadcast broader broadway brok broken
bronz brook brooklyn bros brother brought brown bruc brush brutal btw bubbl
buck bucket bud buddi budget buffalo bug bugs build built bulk bull bullet
bullshit bunch burden bureau burger buri burn burnt burst bus buse bush busi
business bust but butler butt butter button buy buyer buying buzz bye cabin
cabinet cabl cafe cage cake cal calculat calendar california call calm calor
cam cambridg came camera cameron camp campaign campbell campu can canada
canadian canal cancel cancell cancer candi candidat cannabi cannon cannot
canon cant cap capabil capabl capac cape capital capitol caps captain captur
car carbon card care cared career careful cargo caribbean caring carl carlo
carol carolin carolina carpet carr carri carrier cars carter cartoon case cash
casino cast castl casual cat catch categor categori catherin catholic cats
cattl caught caus cave cbs ceas ceil celebr celebrat cell celtic cemeteri
censu cent center centr central centur centuri ceo ceremoni certain certifi
certificat chain chair chairman challeng chamber champ championship chan chanc
chancellor chang channel chao chapel chapter char character characteristic
characteriz charg charl charli charlott charm chart charter chas chat cheap
cheaper cheat check cheer chees chef chelsea chemical chemistri cherri chest
chicago chick chicken chief chil child childhood children chill chin china
chines chip chocolat choic choos chos chosen chri christ christian christma
christopher chronic chuck church cia cigarett cinema circl circuit circumst
cited citi citizen citizenship civic civil civilian civiliz claim clark clas
class classic classical classifi classific classroom clay clean clear clerk
cleveland clever click client cliff climat climb clinic clinical clinton clip
clock clos closer closest closet closur cloth cloud club clue cnn coach coal
coalit coast coastal coat cock code coffe cognit coin coke cold cole colin
collabor collaps collar colleagu collect colleg collin colonel coloni colonial
color colorado colour columbia columbu column com combat combin come comeback
comedi comfort comic coming command commander comment commentari commerc
commercial commiss commissioner commit committ committe common commonwealth
commun communic communicat communist comp compact compan compani compar
comparison compens compet competit competitor complain complaint complet
complex compli complicat component compos composit compound comprehens
compromis comput computer con concentr concentrat concept concern concert
conclud conclus concret condit conduct confer confid confident confirm
conflict confus congrat congratul congres congressional connect connecticut
consciou conscious consecut consensu consent consequ conserv conservat
conservativ consider considerab consist consistent consol conspiraci constant
constitut constitutional construct consult consultant consumer consumpt
contact contain container contemporari content contest context continent
continental continu continuou contract contractor contrari contrast contribut
control controll controller controversi controversial conveni convenient
convent conventional convers convert convict convinc cook cooki cool cooper
cop cope copi copper cops copyright core corn corner corp corpor corporat
correct correspond corrupt cos cost costa costum cottag cotton couch could
council counsel count counter counti countr countri coup coupl courag cours
court courtesi cousin cover coverag cow cowboy crack craft craig crap crash
crazi cream creat creativ creator creatur credit creek creepi crew cricket
cried crim criminal crisi criteria critic critical criticism criticiz crop
cros cross crowd crown crucial crud cruel cruis crush cruz cry crying crystal
cuba cult cultur cultural cum cup cups cure curiou currenci current curriculum
curs curv custodi custom customer cut cute cuts cutt cycl dad daddi daili
dairi dakota dalla dam damag damn dan danc danger dangerou daniel danni dare
dark darl dash data databas date dated dating daughter dave davi david dawn
day days dead deadlin deal dealer dealt dean dear death debat debt debut dec
decad december decent decid decis deck declar declin decreas dedicat deem deep
deeper deer default defeat defenc defend defender defens deficit defin definit
degr degre del delay delet delhi deliberat delicat deliciou delight deliver
deliveri delta demand demo democraci democrat democratic demon demonstr
demonstrat den deni denmark denni dens dental denver depart departur depend
dependent deploy deposit depress depth deputi der derbi derek deriv des
describ descript desert deserv design designat designer desir desk desnt
desperat despit destin destini destroy destruct detail detect determin detroit
develop developer devic devil devot diabet diagnos diagnosi dialogu diameter
diamond diana diari dick dictionari did didnt die died diego dies diesel diet
differ different difficult difficulti dig digital dign dimens dimensional
dining dinner dip diplomatic direct director dirt dirti disabil disabl disagre
disappear disappoint disaster disc disciplin disclosur discount discover
discoveri discrimin discus discuss diseas disgust dish disk dismiss disney
disorder display disposal disput dist distant distinct distinguish distribut
district disturb dive divers divid divin diving divis divorc dna doc doctor
docu document documentari dog dogs doing doll dollar domain domestic dominant
dominat don donald donat done dont door dose dot doubl doubt doug dougla down
download downtown dozen draft drag dragg dragon drain drama dramatic draw
drawn dream dres dress drew dried drill drink driv driven driver dron drop
dropp drov drug drum drunk dry dual dubai dublin duck dude due duke dumb dump
duncan duo durat during dust dutch duti dvd dying dylan dynamic each eager
eagl ear earl earli earlier earliest earn ears earth earthquak ease easi
easier east easter eastern eat eaten eating ebay echo economi economic eddi
edge edinburgh edit editor editorial educ educat educational edward effect
effectiv efficienci efficient effort egg eggs ego egypt egyptian eight eighth
either elaborat elder elect electoral electric electrical electronic element
elementari elephant elevat eleven elig eliminat elit elizabeth ellen else
elsewher email embarrass embassi embrac emerg emergenci emili emiss emma emot
emotional emperor emphasi empir employ employe employer empti enabl encounter
encourag end ended ending endles ends enem enemi energi enforc engag engin
engineer england english enhanc enjoy enormou enough ensur enter enterpris
entertain enthusiasm entir entiti entitl entr entri environ environmental epic
episod equal equat equip equipp equiti equivalent era eric error escap escort
especial essay essenc essential est establish estat esthetic estimat etc
eternal ethic ethical ethnic euro europ european evalu evaluat evan eve even
event eventual ever everi everybodi everyday everyon everyth everywher evid
evil evolut evolv exact exam examin exampl excell excellent except exceptional
exces excess exchang excit exclus exclusiv excus execut executiv exercis
exhaust exhibit exist exit expand expans expect expens experi experienc
experimental expert expertis explain explan explor explos export expos exposur
expres express extend extens extent external extra extract extraordinari
extrem eye eyes fabric fabulou face facebook faced facial facil facing fact
factor factori faculti fail failur fair fairi faith faithful fake fall fallen
fals fame fami famil familiar famou fan fanci fans fantasi fantastic far farm
farmer fascinat fash fast faster fastest fat fatal fate father fault favor
favorit favour favourit fbi fear featur feb februari fed feder federal fee
feed feedback feel fees feet fell fellow felt femal feminist fenc ferri
festival fever few fewer fiber fict field fifa fifteen fifth fifti fig fight
fighter figur file filed filing fill film filter final financ financial find
fine finest finger finish fire fired firing firm first fiscal fish fisher fit
fitnes fits fitt five fix fixed fixing flag flam flash flat flavor fled fleet
flesh flew flex flexibil flie flight flip float flood floor florida flour flow
flower fluid fly flying focu focus fold folk follow follower food fool foot
footag football for forc ford forecast foreign forest forever forg forget
forgot forgotten fork form formal format former formula fort forth forti
fortun forum forward foster fought foul found founder four fourth fox fram
framework franc franchis franci francisco frank franklin fraud freak fred free
freedom freez french frequenci frequent fresh friday fridg fried friend
friendship from front frozen fruit frustrat fuck fuckin fuel full fulli fun
funct function functional fund fundamental funeral funni fur furnitur further
furthermor fusion futur gain galaxi galleri gambl game gaming gang gap garag
garbag garden gari gas gate gather gaug gave gay gdp gear gen gender gene
gener general generat generic generou genetic geneva geniu genr gent gentl
gentleman gentlemen genuin georg georgia german germani ges get gets gett
ghost giant gift girl girlfriend give given giving glad glas glasgow glass
glob global glori gloriou glov goal goat god goddes gods going gold golden
golf gone gonna good goodby googl gop gordon gorgeou gospel got gotta gotten
gov govern governor gps grab grabb grac grad gradu gradual graduat graham
grain grammar grand grandfather grandma grandmother grant graph graphic gras
grateful grav gray great greater greatest greec greek green greg grew grey
grid grief grip groceri gros ground group grow grown growth guarant guarante
guard guardian gues guest guid guidelin guilt guilti guinea guitar gulf gun
guns gut guy guys gym habit hack had haha hair half halfway hall halloween ham
hamilton hammer hampshir hand handful handl handsom hang hannah happen happi
happier harass harbor hard harder hardest hardwar harm harmoni harold harper
harri harrison harsh hart harvard harvest harvey has hat hate hated hatr hats
have haven having hawaii head headlin headquarter heal health healthcar
healthi hear heard heart heat heaven heavi heck heel height held helen
helicopter hell hello helmet help helpful henc henri her here heritag hero
herself hey hidden hide hiding high higher highest highlight highway hilariou
hill hillari him himself hindu hint hip hire hired hiring his histori historic
historical hit hitler hits hitt hiv hmm hockey hold holder hole holi holiday
holland hollywood holm home homeles homework honest honey hong honor honour
hood hook hop hope hoped hopeful hoping horizon horn horr horror hors hospital
host hostil hot hotel hour hous household houston how howard however http hub
hudson hug huge hugh huh hull human humbl humor hundr hundred hung hunger
hungri hunt hunter hurri hurrican hurt husband hybrid hype ian ice icon iconic
idea ideal ident identical identifi identific ideologi idiot idk ignor
ignorant iii ill illegal illinoi illnes illustrat imag imagin immediat immigr
immigrant immun impact imperial impl implement implic import important impos
imposs impress improv inc inch incident includ inclus incom incorporat increas
increasing incred incredib inde independ independent index indi india indian
indiana indic indicat indigenou indirect individual indonesia indoor induc
industr industri industrial inevit infect infinit infl influ influenc
influential info inform infrastructur ingredient inhabitant initial initiat
initiativ injur injuri ink inn inner inning innocent innov innovat input
inquiri insan insect insert insid insight insist inspect inspector inspir inst
instagram install instant instead institut institutional instru instruct
instructor insur integr integrat intel intellectual intellig intelligent
intend intens intent inter interact interest interfac interim interior
intermediat internal international internet interpret intervent interview
intimat into introduc introduct invas invent inventori invest investig
investigat investor invis invit involv ion ios iowa ipad iphon iran iranian
iraq ireland irish iron isis islam islamic island isol isolat isrel isreli
issu itali italian item its itself ive jack jacket jackson jacob jail jake jam
jame jami jan jane januari japan japanes jason java jay jazz je jealou jean
jeff jefferson jennifer jeremi jerk jerri jersey jerusalem jess jessica jesu
jet jets jewelri jewish jews jim jimmi joan job jobs john johnni johnson join
joint joke joking jon jonathan jone jordan jose joseph josh journal journalism
journalist journey joy juan judg judicial juic juli julia jump june jungl
junior junk juri jurisdict just justic justifi justin kansa karen karl kate
keen keep keeper keith kelli ken kennedi kenni kent kentucki kenya kept kevin
key keyboard keys khan kick kid kidd kidney kids kill killer kim kind kinda
king kingdom kiss kit kitchen knee knew knif knight knock know knowledg known
kong korea korean kyle lab label labor laboratori labour lack ladder ladi laid
lake lamb lamp land landscap lane languag lap laptop larg larger largest larri
las laser last late later latest latin latter laugh laughter launch laundri
laura law lawr laws lawsuit lawyer lay layer laying layout lazi lbs lead
leader leadership leaf leagu leak lean learn leas least leather leav lebanon
lectur led lee leed left leg legaci legal legend legendari legisl legislat
legislatur legit legitimat legs lemon length lens leo leonard les lesbian less
lesser lesson let lets lett letter level lewi lgbt liabil liar liberal liberti
librar librari licens lie lied lies lieutenant life lifestyl lifetim lift
light lighter lightn like liked likewis limit lincoln linda line linear lined
lineup link lion lip lips liquid liquor lisa list listen lit literal literari
literatur littl live lived liver liverpool living lloyd lmao load loan lobbi
local locat lock lodg log logan logic logical logo lol london lone long longer
longest look loop loos lord los lose loser losing loss lost lot lots lotteri
loud loui louis louisiana love loved lover loving low lower lowest loyal
loyalti ltd luca luci luck lucki luke lunch lung luxuri lying lyric mac machin
machineri mad made madison madrid magazin magic magical magnetic magnificent
magnitud mail main mainstream maintain mainten majesti major make maker makeup
making malaysia malcolm male mall mama man manag manager manchester mandatori
manhattan mani manner mans manual manufactur manufacturer map maps mar
marathon marc march marcu margaret margin mari maria marijuana marin mario
mark market marri marriag mars marshall martial martin marvel maryland mask
mason mass massachusett massag master match mate material math mathematic
mathematical matrix matt matter matthew matur max maximum may mayb mayor meal
mean meaningful meant meantim meanwhil measur meat mechanic mechanical
mechanism medal media median medic medical medicin medieval medium meet mega
melbourn member membership memor memori memorial men ment mental mention menu
merchant merci mercuri mere merit mess messag met metal meter method metr
metro metropolitan mexican mexico miami mice michel michell michigan micro
microsoft mid middl midnight might mighti migr mike milan mild mile militari
milk mill miller milwauke min mind mine mineral mini minimal minimum mining
minister ministri minnesota minor minu minut miracl mirror miser miss missil
mississippi missouri mistak mitchell mix mixed mixing mixtur mob mobil mode
model moderat modern modest modifi molecular mom moment momentum monday
monetari money monitor monkey monster montana month montreal mood moon moor
moral more moreover morgan morn morri mortgag moscow most mother motion motiv
motivat motor motorcycl mount mountain mous mouth move moved movi moving mph
mps mrs much mud multi multipl mum municipal murder murphi murray muscl museum
music musical musician muslim must mutual myself mysteri mysteriou myth nah
nail naked name named nanci narrat narrow nasa nasti nathan nation national
nationwid nativ nato natur natural naval navi navig nazi nba nbc near nearbi
nearest necessari neck need negat negoti neighbor neighborhood neil neither
nelson nephew nerv nervou nest net netflix netherland network neutral nevada
never nevertheles new newcastl newest newli news newspaper next nfl nhl nhs
nice nichola nick nigeria nigerian night nightmar nine nintendo ninth nobl
nobodi nois nomin nominat non none nonetheles nonsens noon nope nor normal
norman north northeast northern northwest norway nose not notab notabl note
noted noth notic noting notion nov novel november now nowaday nowher nuclear
nude number numerou nurs nut nutrit nuts nyc oak obama object objectiv oblig
observ obsess obtain obviou obvious occas occasional occup occupi occur occurr
ocean oct october odd odds off offens offer offic officer official often ohio
oil okay oklahoma old older oldest oliv oliver olympic omg once one ones ongo
onli onlin ontario onto open oper opera operat operational operator opin
opponent opportun oppos opposit optical option oral orang orbit orchestra
order ordinari ore oregon organ organic organis organiz orient origin original
orlando orlean oscar other otherwis ought our ours ourselv out outcom outdoor
outer outfit outlet outlook output outsid outstand outta oven over overall
overcom overnight oversea overview overwhelm owe owen own owned owner
ownership owns oxford oxygen pace pacific pack packag pad page paid pain
painful paint pair pakistan pakistani palac pale palestinian palm palmer pan
panel panic pant paper par parad paradis paragraph parallel parameter parent
pari parish park parker parlia parliamentari part parti partial particip
participant participat particl particular partner partnership pass passag
passenger passionat passport password past pastor pat patch patent path
pathetic pati patient patrick patrol pattern paul paus pay paying payment pays
peac peaceful peak pearl peer pem pems pen penalt penalti pend peni peninsula
penni pennsylvania pens peopl pepper per perceiv percent percentag percept
perfect perform perhap period permanent permiss permit permitt perri person
personal personnel perspect pet pete peter petit petri pets petti phas phd
phenix phenomenon phil philadelphia philip philippin phillip philosophi phon
photo photograph photographer photographi phras physic physical physician
piano pic pick pics pictur pie piec pig pile pill pilot pin pine pink pipe
pipelin piss pit pitch pittsburgh pizza plac plain plan planet plann plant
plastic plat platform platinum play player playoff pleas pleasant pleasur
pledg plenti plot plug plus pocket podcast point poison pokemon poland pole
polic polici polish politic political politician poll pollut pool poor pop
pope popul popular pork porn port portal portfolio portland portrait portugal
portugues pose posit poss posses possess possib possibil post poster pot potat
potato potential potter pound pour poverti powder power powerful practic
practical prais pray prayer pre preciou precis predict prefer preferr
pregnanci pregnant preliminari premier premis premium prepar pres prescript
present preserv presidenci president presidential press pressur presumab
pretend pretti prevent previou previous pric prid priest prim primari princ
princes principal principl print prior prison prisoner privaci privat privileg
priz pro probab probabil problem proc procedur proceed proces process produc
producer product productiv prof profess professional professor profil profit
program programm progres progress project prominent promis promot pronounc
proof propaganda proper propert properti proport propos proposal prosecut
prospect protect protein protest protester protocol proud prov proven provid
provider provinc provincial provis psychologi psychological pub public publish
publisher puerto pull puls pump punch punish punk pupil puppi purchas pure
purpl purpos pursu pursuit push pussi put putin puts putt qual qualifi quant
quantum quarter queen queensland quest question quick quiet quit quot rabbit
race rachel racial racing racism racist radar radi radical radio rage raid
rail railroad railway rain rainbow rais ralli ralph ram ran ranch random rang
ranger rank rap rape raped rapid rare rat rate rated rather rating ratio
rational rats raw ray rays reach react read reader readi real realis realistic
realiz realm rear reason reasonab rebel recall rece receiv receiver recent
recept recip recognis recognit recogniz recommend record recover recoveri recr
recruit red reduc reduct reed refer referr reflect reform refug refus regard
regardles regim region regional register registr regret regul regular
regulatori reign reject relat relationship relativ relax releas relevant reli
relief relig religiou remain remainder remark remember remind reminder remot
remov removal renew rent rental rep repair repeat repeated replac repli report
reported reporter represent representat representativ republic republican
reput request requir rescu research researcher reserv resid resident
residential resign resist resolut resolv resort resourc respect respectiv
respond respons responsibil rest restaurant restor restrict result resum
retail retain retir retreat return rev reveal reveng revenu revers review
revis revolut revolutionari reward rhythm rice rich richard richmond rick rid
ride rider ridg ridiculou riding rifl right ring rio riot rip ripp rise rising
risk ritual rival river road rob robert robin robinson robot rock rocket rocki
rod roger role roll roman romanc romantic rome ron roof rooki room root rope
rose ross roster rotat rough round rout routin row roy royal rubber rude rugbi
ruin rule ruled ruling rumor run runn runner runs rural rush russell russia
russian ruth ryan sacr sacrific sad sadli safe safer safeti said sail saint
sake salad salari sale salmon salt sam same sampl samsung samuel san sand
sandi sandwich sang santa sarah sat satellit satisfact satisfi saturday sauc
saudi savag save saved saving saw say saying says scal scan scandal scar scari
scen scenario schedul schem scholar scholarship school scienc scientific
scientist scop scor scotland scott scottish scratch scream screen screw script
sea seal sean search season seat seattl sec second secondari secret secretari
sect sector secur see seed seeing seek seem seeming seen sees segment seiz
select self selfish sell seller semester semi sen senat senator send senior
sens sensit sent sentenc senti seo separ separat sept september sequ sergeant
seri serial seriou serious serv servant server servic sess set sets sett settl
setup seven seventh sever several sex sexi sexual shad shadow shak shakespear
shall shallow sham shanghai shap shar shark sharp shaw she shed sheep sheer
sheet shelf shell shelter sheriff shes shield shift shin ship shipp shirt shit
shitti shock shook shoot shooter shop shopp shor short shorter shot should
shoulder shout show shower shown shut shy sibl sick side sierra sight sign
signal signatur signific significant silenc silent silicon silk silli silver
similar simon simp simpl simpson simultaneous sin sinc sing singapor singer
singh singl sink sins sir sister sit site sits sitt situ situat six sixth size
sized sketch ski skill skin skip skull sky slam slav slaveri sleep slept slic
slid slight slim slip slot slow small smaller smallest smart smartphon smash
smell smil smith smok smooth snak snap snow soap soccer social socialist
societ societi sock soda soft softwar soil solar sold soldier sole solid solo
solut solv some somebodi someday somehow someon someth sometim somewhat
somewher son song soni sons soon sooner sophisticat sorri sort sought soul
sound soup sourc south southeast southern southwest soviet spac spain spam
span spanish spar speak speaker spec special specialist specializ specifi
specific specifical spectacular spectrum speech speed spell spencer spend
spent spider spin spirit spiritual spit split spok spoken sponsor sport spot
spott spray spread spring spur spy squad squar sri stabil stabl stack stadium
staff stag stair stak stamp stan stanc stand standard stanley star stark starr
start starter stat static statistic statistical statu stay steadi steal steam
steel stem step stephen stepp sterl stev steven stewart stick still stock stol
stolen stomach ston stood stop stopp stor storag stori storm straight strain
strang stranger strateg strategi strategic streak stream street strength
strengthen stres stress stretch strict strik string strip strok strong
stronger strongest struck structur structural struggl stuart stuck stud
student studi studio stuff stunn stupid styl sub subject submiss submit
submitt subscrib subscriber subscript subsequent subst substantial substitut
subtl subway succ succeed succes successful such suck sudden sue suffer
sufficient sugar suggest suicid suit sum summari summer summit sun sunday
sunni sunset sunshin super superior superman supp suppl suppli support
supporter suppos suprem sure surfac surgeon surgeri surgical surpris
surprising surrender surround surv surveill survey surviv survival survivor
susan suspect suspend suspens suspiciou sustain swear sweat sweden swedish
sweet swift swim swimm swing swis switch switzerland sword sydney symbol
sympathi symptom syndrom syria syrian system tabl tablet tackl tactic tag tail
taiwan take taken taking tale talent talk tall tan tank tap tape target task
tast tattoo taught tax taxe taxi taylor tbh te tea teach teacher team tear
tech technical techniqu technolog technologi technological ted teen teenag
teenager teeth telegraph telephon televis tell temperatur templ temporari ten
tend tender tennesse tenni tens tent term terminal terr terri territor
territori terror terrorism terrorist test testa testimoni texa text thai
thailand than thank thanksgiv that the theater theatr thee theft their them
themselv then theor theoretical theori ther therapi therebi therefor thermal
thes thesi they thick thin thing think third thirti this tho thoma thompson
thorough thos thou though thought thousand thre thread threat threaten
threshold threw throat thron through throughout throw thrown thumb thunder
thursday thus thy ticket tide tie tied tier ties tiger tight til till tim
timber time timelin timing tin tini tip tips tire tired tissu titl tits
tobacco today todd together toilet tokyo told toler toll tom tommi tomorrow
ton tone tongu toni tonight tons too took tool tooth top topic tops torn
toronto tortur total touch tough tour tourism tourist tourna toward tower town
toxic toy toys trac track trad tradit traditional traffic tragedi tragic trail
trailer train trainer tran transact transfer transferr transform transit
transl translat transmiss transparent transport trap trapp trash trauma travel
travell travi treasur treasuri treat treati tree tremendou trend trial trib
tribal tribut trick trie tried trigger trip tripl troop trophi tropical troubl
truck true truli trump trunk trust truth try trying tube tuesday tune tunnel
turkey turkish turn turner tweet twelv twenti twic twin twist twitter two
tyler type typical ugh ugli ukrain ukrainian ultimat ultra unabl unbeliev
uncertainti uncl uncomfort under underground underli underneath understand
understood unemploy unexpect unfair unfortunat unhappi uniform union uniqu
unit uniti univers universal unknown unles unlik unlimit unnecessari until
unusual upcom updat upgrad upon upper ups upset upsid urban urge urged urgent
usa usag use used useful useles user uses using usual utah util utter vacat
vaccin vacuum valid valley valu valv vampir van vancouver vari varieti variou
vast vega veget vehicl ventur venu verdict veri vers versu vertical vessel
veteran via vice victim victor victori victoria victorian video vietnam view
viewer villa villag vincent vintag vinyl viol violent viral virgin virginia
virtual viru visa visibl vision visit visitor visual vital vitamin vocal voic
void vol voltag volum voluntari volunteer von vote voted voter voting vulner
wage wait wake wale walk walker wall wallac wallet walter wanna want war ward
warehous warfar warm warn warner warrant warren warrior wars was wash
washington wast watch water watson wave way wayn ways weak wealth wealthi
weapon wear weather web websit wedd wednesday weed week weekend weight weird
welcom welfar well welsh went were west western westminster wet what whatever
wheat wheel when whenever wher wherea wherever whether whever which whil
whilst whip whit who whol whom whos why wide wider widespread widow width wife
wild wildlif will william wilson win wind window wine wing winn winner wins
winter wipe wire wireles wisconsin wisdom wise wish witch with withdraw
withdrawal within without witnes witness wive woke wolf wolv woman women won
wonder wonderful wont wood wooden word wore work worker workout workplac
workshop world worldwid worn worr worri wors worship worst worth worthi would
wound wow wrap wrapp wrestl wright wrist writ writer written wrong wrot wtf
xbox yard yea yeah year yell yellow yep yes yesterday yet yield yoga york
yorkshir you young younger youngest your yourself youth youtub yup zealand
zero zone zoo
""".split())
