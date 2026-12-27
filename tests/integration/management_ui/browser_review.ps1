param([int] $DebugPort, [int] $FixturePort, [string] $Output, [string] $Login, [switch] $Registry, [switch] $Modules, [switch] $Delegates, [switch] $Unified, [switch] $Consolidated, [switch] $Frontend)
$ErrorActionPreference = 'Stop'
$socket = [Net.WebSockets.ClientWebSocket]::new()
$timeout = [Threading.CancellationTokenSource]::new(75000)
try {
    $pages = Invoke-RestMethod "http://127.0.0.1:$DebugPort/json/list"
    $page = $pages | Where-Object { $_.type -eq 'page' } | Select-Object -First 1
    $socket.ConnectAsync([uri] $page.webSocketDebuggerUrl, $timeout.Token).GetAwaiter().GetResult() | Out-Null
    $script:serial = 0
    function Invoke-CDP([string] $Method, [hashtable] $Params = @{}, [string] $Session = "") {
        $script:serial++
        $request = @{id=$script:serial; method=$Method; params=$Params}
        if ($Session) { $request.sessionId = $Session }
        $bytes = [Text.Encoding]::UTF8.GetBytes(($request | ConvertTo-Json -Depth 8 -Compress))
        $socket.SendAsync([ArraySegment[byte]]::new($bytes), [Net.WebSockets.WebSocketMessageType]::Text, $true, $timeout.Token).GetAwaiter().GetResult() | Out-Null
        do {
            $buffer = [byte[]]::new(65536)
            $message = [IO.MemoryStream]::new()
            do {
                $result = $socket.ReceiveAsync([ArraySegment[byte]]::new($buffer), $timeout.Token).GetAwaiter().GetResult()
                if ($result.MessageType -eq 'Close') { throw "Browser debugger closed" }
                $message.Write($buffer, 0, $result.Count)
            } until ($result.EndOfMessage)
            $reply = [Text.Encoding]::UTF8.GetString($message.ToArray()) | ConvertFrom-Json
            $message.Dispose()
        } until ($reply.id -eq $script:serial)
        if ($reply.error) { throw "Browser method failed: $Method ($($reply.error.message))" }
        return $reply.result
    }
    function Evaluate([string] $Expression, [hashtable] $Context = @{}) {
        $params = @{expression=$Expression; returnByValue=$true; awaitPromise=$true}
        if ($Context.id) { $params.contextId = $Context.id }
        $response = Invoke-CDP Runtime.evaluate $params $Context.session
        if ($response.exceptionDetails) { throw ("Browser evaluation failed: " + $response.exceptionDetails.exception.description) }
        return $response.result.value
    }
    function Wait-UI([string] $Condition, [hashtable] $Context = @{}) {
        for ($attempt = 0; $attempt -lt 80; $attempt++) {
            if (Evaluate $Condition $Context) { return }
            Start-Sleep -Milliseconds 125
        }
        throw ("Screen assertion failed: " + $Condition + " | " + (Evaluate "document.body?.innerText?.slice(-1200)" $Context))
    }
    function Click([string] $Label) {
        $literal = $Label | ConvertTo-Json -Compress
        $null = Evaluate "Array.from(document.querySelectorAll('button')).find(x => x.textContent === $literal && x.offsetWidth && !x.disabled).click()"
    }
    function Capture([string] $Name) {
        $image = Invoke-CDP Page.captureScreenshot @{format='png'; fromSurface=$true}
        [IO.File]::WriteAllBytes((Join-Path $Output $Name), [Convert]::FromBase64String($image.data))
    }
    function Close-FixtureBrowser {
        try { $null = Invoke-CDP Browser.close } catch { }
    }
    function Set-Viewport([int] $Width, [int] $Height, [bool] $Mobile = $false) {
        $null = Invoke-CDP Emulation.setDeviceMetricsOverride @{
            width=$Width; height=$Height; deviceScaleFactor=1; mobile=$Mobile
        }
    }
    function Set-Theme([string] $Theme) {
        $null = Evaluate "(() => {const theme=document.querySelector('#theme');theme.value='$Theme';theme.dispatchEvent(new Event('change'));})()"
    }
    function Get-MonitorContext {
        for ($attempt = 0; $attempt -lt 40; $attempt++) {
            $target = (Invoke-CDP Target.getTargets).targetInfos |
                Where-Object { $_.type -eq 'iframe' -and $_.url -like '*/workspace/monitor' } |
                Select-Object -First 1
            if ($target) {
                $attached = Invoke-CDP Target.attachToTarget @{targetId=$target.targetId;flatten=$true}
                return @{session=$attached.sessionId}
            }
            $frame = (Invoke-CDP Page.getFrameTree).frameTree.childFrames |
                Where-Object { $_.frame.url -like '*/workspace/monitor' } | Select-Object -First 1
            if ($frame) {
                $world = Invoke-CDP Page.createIsolatedWorld @{frameId=$frame.frame.id;worldName="frontend-review"}
                return @{id=$world.executionContextId}
            }
            Start-Sleep -Milliseconds 125
        }
        throw "Monitoring frame did not load"
    }
    function Review-FrontendMonitor {
        $context = Get-MonitorContext
        Wait-UI "document.querySelector('[data-target=overview]').getAttribute('aria-current')==='page'" $context
        Set-Theme "dark"
        Wait-UI "getComputedStyle(document.documentElement).colorScheme==='dark'" $context
        Wait-UI "document.querySelector('[data-view=overview]').innerText.includes('9,975.25 USD') && document.querySelector('[data-view=overview]').innerText.includes('10.25 USD') && !document.body.innerText.includes('synthetic-beta')" $context
        Wait-UI "document.documentElement.scrollWidth===document.documentElement.clientWidth" $context
        Capture "10-dashboard-desktop-dark.png"
        Set-Theme "light"
        Wait-UI "getComputedStyle(document.documentElement).colorScheme==='light'" $context
        Capture "11-dashboard-desktop-light.png"
        $frameRect = Evaluate "document.querySelector('#shell-panel iframe').getBoundingClientRect().toJSON()"
        $linkRect = Evaluate "document.querySelector('[data-target=accounts]').getBoundingClientRect().toJSON()" $context
        $mouse = @{x=$frameRect.x+$linkRect.x+12; y=$frameRect.y+$linkRect.y+8; button="left"; clickCount=1}
        $null = Invoke-CDP Input.dispatchMouseEvent ($mouse + @{type="mousePressed"})
        $null = Invoke-CDP Input.dispatchMouseEvent ($mouse + @{type="mouseReleased"})
        Wait-UI "document.activeElement.tagName==='H2' && document.querySelector('[data-target=accounts]').getAttribute('aria-current')==='page'" $context
        $null = Evaluate "const filter=document.querySelector('[data-view=accounts] input');filter.value='no fixture matches';filter.dispatchEvent(new Event('input'))" $context
        Wait-UI "!document.querySelector('[data-view=accounts] [data-no-match]').hidden" $context
        $null = Evaluate "filter.value='alpha';filter.dispatchEvent(new Event('input'))" $context
        Wait-UI "document.querySelector('[data-view=accounts] [data-no-match]').hidden && !document.querySelector('[data-view=accounts] [data-row]').hidden" $context
        $null = Evaluate "document.querySelector('[data-target=shiva]').click()" $context
        Wait-UI "document.querySelector('[data-view=shiva]:not([hidden])').innerText.includes('unavailable')" $context
        Capture "12-execution-unavailable.png"
        $null = Evaluate "document.querySelector('.nav summary').click();document.querySelector('[data-target=notifications]').click()" $context
        Wait-UI "document.querySelector('[data-view=notifications]:not([hidden])').innerText.includes('no scoped projection')" $context
        $null = Evaluate "document.querySelector('.nav summary').click();document.querySelector('[data-target=overview]').click()" $context
        Set-Viewport 390 844 $true
        Wait-UI "innerWidth<420 && document.documentElement.scrollWidth===document.documentElement.clientWidth" $context
        Wait-UI "document.documentElement.scrollWidth===document.documentElement.clientWidth"
        Capture "13-dashboard-mobile-light.png"
        Set-Theme "dark"
        Wait-UI "getComputedStyle(document.documentElement).colorScheme==='dark'" $context
        Capture "14-dashboard-mobile-dark.png"
    }

    if ($Frontend) { Set-Viewport 1440 1000 }
    $null = Invoke-CDP Page.navigate @{url="https://127.0.0.1:$FixturePort/workspace"}
    Wait-UI "document.readyState === 'complete' && !!document.querySelector('#login')"
    Wait-UI "window.isSecureContext"
    Capture "01-sign-in.png"
    $loginLiteral = $Login | ConvertTo-Json -Compress
    $null = Evaluate "document.querySelector('#login').elements.name.value='operator'; document.querySelector('#login').elements.secret.value=$loginLiteral; true"
    Click "Sign in"
    if ($Unified) {
        Wait-UI "!!document.querySelector('#directory-heading') && !document.querySelector('#shell-nav').hidden"
        Click "Monitoring"
        Wait-UI "document.querySelector('#shell-panel iframe')?.getAttribute('src')==='/workspace/monitor'"
        $null = Evaluate "fetch('/workspace/monitor').then(async r=>{if(!r.ok||!(await r.text()).includes('Read-only monitoring'))throw Error('monitor');})"
        Start-Sleep -Milliseconds 250
        Capture "01-monitoring.png"
        Click "Management"
        Wait-UI "!document.querySelector('#directory').hidden"
        Wait-UI "Array.from(document.querySelectorAll('#shell-nav button')).map(b=>b.textContent).join('/')==='Management/Monitoring/Launcher' && Array.from(document.querySelectorAll('#workspace .tabs button')).some(b=>b.textContent==='Modules')"
        Capture "02-management.png"
        Click "Launcher"
        Wait-UI "document.body.innerText.includes('Inert offline fixture')"
        Click "Run diagnostics"
        Wait-UI "document.body.innerText.includes('fixture_storage')"
        Capture "03-launcher-diagnostics.png"
        Click "Start inert fixture"
        Wait-UI "[...document.querySelectorAll('#shell-panel button')].some(b=>b.textContent==='Stop inert fixture')"
        Capture "04-launcher-running.png"
        Click "Stop inert fixture"
        Wait-UI "[...document.querySelectorAll('#shell-panel button')].some(b=>b.textContent==='Start inert fixture')"
        Click "Sign out"
        Wait-UI "document.querySelector('#shell-panel').hidden && document.querySelector('#shell-nav').hidden"
        Write-Output "DM7 browser passed unified tabs, scoped monitoring, bounded diagnostics, inert start and stop, and logout."
        Close-FixtureBrowser
        return
    }
    if ($Delegates) {
        Wait-UI "!!document.querySelector('#directory-heading')"
        $null = Evaluate "const sourcePath='/workspace/modules/ruleswatcher/system/source'; const dm6Proposal=(async()=>{const r=await request(sourcePath+'/proposals',{expected_desired:0,fresh_seconds:600}); if(r.status!==201)throw Error('proposal '+r.status); return r.data;})(); dm6Proposal"
        $null = Evaluate "dm6Proposal.then(async p=>{const r=await request(sourcePath+'/applications',p);if(r.status!==409)throw Error('premature apply')})"
        Click "Sign out"
        Wait-UI "!document.querySelector('#signin').hidden"
        $null = Evaluate "document.querySelector('#login').elements.name.value='reviewer'; document.querySelector('#login').elements.secret.value=$loginLiteral; true"
        Click "Sign in"
        Wait-UI "!!document.querySelector('#directory-heading')&&!document.querySelector('#workspace').hidden"
        $null = Evaluate "dm6Proposal.then(async p=>{const r=await request(sourcePath+'/reviews',{...p,decision:'approve'});if(r.status!==200)throw Error('independent review '+r.status)})"
        Click "Sign out"
        Wait-UI "!document.querySelector('#signin').hidden"
        $null = Evaluate "document.querySelector('#login').elements.name.value='operator'; document.querySelector('#login').elements.secret.value=$loginLiteral; true"
        Click "Sign in"
        Wait-UI "!!document.querySelector('#directory-heading')&&!document.querySelector('#workspace').hidden"
        $null = Evaluate "dm6Proposal.then(async p=>{const r=await request(sourcePath+'/applications',p);if(r.status!==200||r.data.status!=='applied')throw Error('application '+r.status);const replay=await request(sourcePath+'/recovery',{...p,operation:r.data.operation});if(replay.data.evidence!==r.data.evidence)throw Error('receipt mismatch')})"
        Click "Modules"
        Wait-UI "document.querySelectorAll('.card:not([hidden]) select')[0]?.options.length===11"
        $null = Evaluate "const picker=document.querySelector('.card:not([hidden]) select');picker.value='ruleswatcher';picker.dispatchEvent(new Event('change'));true"
        Wait-UI "document.body.innerText.includes('Offline source registry') && document.body.innerText.includes('verified')"
        Wait-UI "document.body.innerText.includes('Applied source version') && document.body.innerText.includes('Disabled')"
        Capture "01-applied-disabled-source.png"
        $null = Evaluate "document.querySelectorAll('.card:not([hidden]) section form input').forEach(x=>x.value='1');true"
        Click "Validate preview"
        Wait-UI "document.body.innerText.includes('Preview validated. No settings were saved.')"
        Capture "02-budget-preview-only.png"
        $null = Invoke-CDP Page.reload
        Wait-UI "!!document.querySelector('#signin')&&!document.querySelector('#signin').hidden"
        $null = Evaluate "document.querySelector('#login').elements.name.value='operator';document.querySelector('#login').elements.secret.value=$loginLiteral;true"
        Click "Sign in"
        Wait-UI "!!document.querySelector('#directory-heading')&&!document.querySelector('#workspace').hidden"
        $null = Evaluate "request('/workspace/modules/ruleswatcher/system/source').then(r=>{if(r.data.applied!==1||r.data.registry!=='verified')throw Error('reload evidence')})"
        Write-Output "DM6 browser passed distinct proposer and reviewer sessions, disabled source registration, original receipt lookup, projection, preview, and reload."
        Close-FixtureBrowser
        return
    }
    if ($Modules) {
        Wait-UI "!!document.querySelector('#directory-heading')"
        $null = Evaluate "request('/workspace/registration',{platform:'fixture-terminal',broker:'fixture-broker',server:'fixture-server',account_type:'evaluation',alias:'Module-fixture',account_number:'00045',login_id:'offline-fixture',currency:'USD'},{key:crypto.randomUUID()}).then(async r=>{if(r.status!==200)throw Error('registration');const a=(await request('/workspace/accounts/'+r.data.account_handle)).data;return request('/accounts/'+a.handle+'/configurations',{module:'shiva',payload:{...a.configuration,alias:a.alias}},{key:crypto.randomUUID()})})"
        Click "Modules"
        Wait-UI "document.querySelectorAll('.card:not([hidden]) select')[0]?.options.length===11"
        $null = Evaluate "const selectors=document.querySelectorAll('.card:not([hidden]) select'); selectors[1].value=selectors[1].options[1].value; selectors[1].dispatchEvent(new Event('change')); true"
        Wait-UI "document.body.innerText.includes('Evidence') || document.body.innerText.includes('Version evidence')"
        Click "Read bounded account audit"
        Wait-UI "document.querySelector('.card:not([hidden]) section ol li')?.textContent.includes('draft')"
        Capture "01-account-evidence.png"
        $moduleOptions = Evaluate "Array.from(selectors[0].options, option => ({id:option.value, title:option.textContent}))"
        foreach ($module in $moduleOptions) {
            $id = $module.id | ConvertTo-Json -Compress
            $title = $module.title | ConvertTo-Json -Compress
            $null = Evaluate "selectors[0].value=$id; selectors[0].dispatchEvent(new Event('change')); true"
            Wait-UI "Array.from(document.querySelectorAll('.card:not([hidden]) section h3')).some(h => h.textContent===$title)"
        }
        $null = Evaluate "selectors[0].value='notifications';selectors[0].dispatchEvent(new Event('change'));true"
        Wait-UI "document.querySelector('.card:not([hidden]) section h3')?.textContent==='Notifications' && document.body.innerText.includes('Saving and applying module settings are unavailable.')"
        Capture "04-notifications-preview.png"
        $null = Evaluate "const picker=document.querySelector('.card:not([hidden]) select'); picker.value='ruleswatcher'; picker.dispatchEvent(new Event('change')); true"
        Wait-UI "document.querySelectorAll('.card:not([hidden]) section form input').length===4"
        $null = Evaluate "document.querySelectorAll('.card:not([hidden]) section form input').forEach(x=>x.value='1'); true"
        Click "Validate preview"
        Wait-UI "document.body.innerText.includes('Preview validated. No settings were saved.')"
        $null = Evaluate "document.querySelector('.card:not([hidden]) section form').scrollIntoView({block:'center'}); true"
        Capture "02-ruleswatcher-preview.png"
        $null = Invoke-CDP Emulation.setDeviceMetricsOverride @{width=400; height=900; deviceScaleFactor=1; mobile=$true}
        $null = Evaluate "picker.value='prop-simulator'; picker.dispatchEvent(new Event('change')); true"
        Wait-UI "document.body.innerText.includes('separate simulator contract') && document.documentElement.scrollWidth<=400"
        Capture "03-simulator-unavailable.png"
        Write-Output "DM5 browser passed eleven module navigation, account version and audit evidence, typed preview, and narrow unavailable state."
        Close-FixtureBrowser
        return
    }
    if ($Registry) {
        Wait-UI "document.querySelector('#directory-heading')?.textContent === 'Registered accounts'"
        Wait-UI "document.body.innerText.includes('No registered accounts')"
        Capture "01-empty-directory.png"
        Click "New offline account"
        $null=Evaluate "const platformInput=document.querySelector('#panel select');platformInput.value='fixture-terminal';platformInput.dispatchEvent(new Event('change'));true"
        Click "Continue"
        Wait-UI "document.querySelector('#step-title')?.textContent === 'Account identity'"
        $null=Evaluate "const fields=document.querySelectorAll('#panel input');fields[0].value='Offline-0042';fields[1].value='000042';fields[2].value='fixture-login';true"
        Capture "02-register-account.png"
        Click "Register offline account"
        Wait-UI "document.querySelector('#step-title')?.textContent === 'Credentials'"
        Wait-UI "document.body.innerText.includes('Offline account registered')"
        $null=Evaluate "document.querySelector('#panel input[type=password]').value='synthetic-registry-browser';true"
        Click "Store synthetic credential"
        Wait-UI "document.body.innerText.includes('1 credential handle(s) returned')"
        Click "Continue"
        Click "Check draft fields"
        Click "Continue"
        Click "Verify Trading password"
        Wait-UI "document.body.innerText.includes('Synthetic provider entry verified')"
        for ($step=5;$step -lt 9;$step++) { Click "Continue" }
        Wait-UI "document.querySelector('#step-title')?.textContent === 'Review & save'"
        Capture "03-registration-and-draft.png"
        Click "Save configuration draft"
        Wait-UI "document.body.innerText.includes('None confirmed')"
        Click "Associate Trading password"
        Wait-UI "document.body.innerText.includes('Credential association recorded')"
        Click "Validate saved version"
        Wait-UI "document.body.innerText.includes('Request approval')"
        Click "Request approval"
        Wait-UI "document.body.innerText.includes('Awaiting approval')"
        Click "Approve"
        Wait-UI "document.body.innerText.includes('Apply approved version')"
        Click "Apply approved version"
        Wait-UI "document.querySelector('#panel .metric:nth-child(2) strong')?.textContent === 'v1'"
        Click "Accounts"
        Wait-UI "!document.querySelector('#directory').hidden && Array.from(document.querySelectorAll('#directory button')).some(b=>b.textContent==='Offline-0042')"
        Capture "04-registered-directory.png"
        Click "Offline-0042"
        Wait-UI "document.querySelector('#detail-heading')?.textContent==='Account detail'"
        Wait-UI "document.body.innerText.includes('Registered offline account')"
        Capture "05-registered-detail.png"
        $null=Evaluate "const aliasInput=Array.from(document.querySelectorAll('#detail label')).find(x=>x.textContent==='Desired alias').querySelector('input');aliasInput.value='Offline-revised';true"
        Click "Create desired revision"
        Wait-UI "document.querySelector('#detail .metric:first-child strong')?.textContent === 'v2'"
        Wait-UI "document.querySelector('#detail .metric:nth-child(2) strong')?.textContent === 'v1'"
        Wait-UI "document.querySelector('#detail').innerText.includes('Superseded') && !document.querySelector('#detail').innerText.includes('Configuration state unavailable')"
        Capture "06-desired-revision.png"
        $null=Invoke-CDP Page.reload
        Wait-UI "!!document.querySelector('#signin')&&!document.querySelector('#signin').hidden"
        $null=Evaluate "document.querySelector('#login').elements.name.value='operator';document.querySelector('#login').elements.secret.value=$loginLiteral;true"
        Click "Sign in"
        Wait-UI "document.body.innerText.includes('Offline-revised')"
        Click "Offline-revised"
        Wait-UI "document.querySelector('#detail .metric:first-child strong')?.textContent === 'v2'"
        Wait-UI "document.querySelector('#detail .metric:nth-child(2) strong')?.textContent === 'v1'"
        Wait-UI "document.querySelector('#detail').innerText.includes('Superseded')"
        if ($Consolidated) {
            Click "Modules"
            Wait-UI "document.querySelectorAll('.card:not([hidden]) select')[0]?.options.length===2"
            $null = Evaluate "const dm8Pick=document.querySelector('.card:not([hidden]) select');dm8Pick.value='ruleswatcher';dm8Pick.dispatchEvent(new Event('change'));true"
            Wait-UI "document.body.innerText.includes('Offline source registry') && document.querySelectorAll('.card:not([hidden]) section form input').length===4"
            $null = Evaluate "document.querySelectorAll('.card:not([hidden]) section form input').forEach(x=>x.value='1');true"
            Click "Validate preview"
            Wait-UI "document.body.innerText.includes('Preview validated. No settings were saved.')"
            Capture "07-module-preview.png"
            Click "Monitoring"
            Wait-UI "document.querySelector('#shell-panel iframe')?.getAttribute('src')==='/workspace/monitor'"
            $null = Evaluate "fetch('/workspace/monitor').then(async r=>{const page=await r.text();if(!r.ok||!page.includes('Read-only monitoring')||page.includes('Offline-revised'))throw Error('monitor isolation');})"
            Start-Sleep -Milliseconds 250
            Capture "08-monitoring.png"
            if ($Frontend) { Review-FrontendMonitor }
            Click "Launcher"
            Wait-UI "document.body.innerText.includes('Inert offline fixture')"
            Click "Run diagnostics"
            Wait-UI "document.body.innerText.includes('fixture_storage')"
            Click "Start inert fixture"
            Wait-UI "Array.from(document.querySelectorAll('#shell-panel button')).some(b=>b.textContent==='Stop inert fixture')"
            Capture "09-launcher-running.png"
            Click "Stop inert fixture"
            Wait-UI "Array.from(document.querySelectorAll('#shell-panel button')).some(b=>b.textContent==='Start inert fixture')"
            Click "Management"
            Wait-UI "document.querySelector('#detail .metric:nth-child(2) strong')?.textContent === 'v1'"
            if ($Frontend) {
                Click "Account detail"
                Wait-UI "document.documentElement.scrollWidth===document.documentElement.clientWidth && !document.querySelector('#detail').hidden && document.querySelector('#detail').innerText.includes('Superseded')"
                $null = Evaluate "document.querySelector('#detail .cards').scrollIntoView({block:'center'}); true"
                Capture "15-configuration-mobile-dark.png"
                Write-Output "Frontend browser passed synchronized themes, scoped equity and P&L, module navigation, filtering, unavailable execution, mobile sizing and superseded state after reload."
            }
        }
        Click "Sign out"
        Wait-UI "!document.querySelector('#signin').hidden"
        Write-Output "Browser passed actual offline registration, nine-step onboarding, credential association, directory, applied and desired version separation, reload and logout."
        if ($Consolidated) { Write-Output "DM8 browser passed integrated onboarding, credential association, configuration history, module preview, scoped monitoring and inert Launcher on one HTTPS host." }
        Close-FixtureBrowser
        return
    }
    Wait-UI "document.querySelector('#step-title')?.textContent === 'Platform & account type'"
    $null = Evaluate "document.querySelector('#panel select').value='fixture-api'; document.querySelector('#panel select').dispatchEvent(new Event('change')); true"
    Wait-UI "Array.from(document.querySelectorAll('#panel button')).find(b=>b.textContent==='Continue').disabled"
    $null = Evaluate "document.querySelector('#panel select').value='fixture-terminal'; document.querySelector('#panel select').dispatchEvent(new Event('change')); document.querySelector('#panel button').focus(); true"
    $null = Invoke-CDP Page.bringToFront
    $null = Invoke-CDP Input.dispatchKeyEvent @{type="rawKeyDown"; key=" "; code="Space"; windowsVirtualKeyCode=32}
    $null = Invoke-CDP Input.dispatchKeyEvent @{type="keyUp"; key=" "; code="Space"; windowsVirtualKeyCode=32}
    Wait-UI "document.querySelector('#step-title')?.textContent === 'Account identity'"
    Wait-UI "document.activeElement.id === 'step-title'"
    $null = Evaluate "let field=document.querySelector('#panel input'); field.value='Fixture-0042'; field.dispatchEvent(new Event('input')); true"
    Capture "02-account-identity.png"
    Click "Continue"
    Wait-UI "document.querySelector('#step-title')?.textContent === 'Credentials'"
    $null = Evaluate "document.querySelector('#panel input[type=password]').value='synthetic-browser-fixture'; true"
    Click "Store synthetic credential"
    Wait-UI "document.body.innerText.includes('1 credential handle(s) returned')"
    Wait-UI "!document.querySelector('#panel input[type=password]').value && localStorage.length===0 && sessionStorage.length===0 && !document.body.innerText.includes('synthetic-browser-fixture')"
    Click "Continue"
    Click "Check draft fields"
    Click "Continue"
    Click "Verify Trading password"
    Wait-UI "document.body.innerText.includes('Synthetic provider entry verified')"
    Capture "03-verification.png"
    Click "Continue"
    Wait-UI "document.querySelector('#step-title')?.textContent === 'Prop-firm rules'"
    $null = Evaluate "document.querySelector('#panel select').value='evaluation'; document.querySelector('#panel select').dispatchEvent(new Event('change')); true"
    Wait-UI "document.body.innerText.includes('Manual limits')"
    Click "Continue"
    Wait-UI "document.body.innerText.includes('Compatibility unknown')"
    Click "Continue"
    Wait-UI "document.querySelector('#step-title')?.textContent === 'Execution permissions'"
    Click "Continue"
    Wait-UI "document.querySelector('#step-title')?.textContent === 'Review & save'"
    Capture "04-review-draft.png"
    Click "Save configuration draft"
    Wait-UI "document.body.innerText.includes('None confirmed') && document.body.innerText.includes('Execution disabled')"
    Click "Validate saved version"
    Wait-UI "document.body.innerText.includes('Request approval')"
    Click "Request approval"
    Wait-UI "document.body.innerText.includes('Awaiting approval')"
    Click "Approve"
    Wait-UI "document.body.innerText.includes('Apply approved version')"
    Click "Apply approved version"
    Wait-UI "document.querySelector('#panel .metric:nth-child(2) strong')?.textContent === 'v1'"
    for ($step = 9; $step -gt 2; $step--) { Click "Back" }
    Wait-UI "document.querySelector('#panel input')?.readOnly && document.querySelector('#panel input').value === 'Fixture-0042'"
    Click "Account detail"
    Click "Read configuration audit"
    Wait-UI "document.querySelectorAll('.audit li').length >= 5"
    Capture "05-account-detail.png"
    $null = Invoke-CDP Emulation.setDeviceMetricsOverride @{width=400; height=860; deviceScaleFactor=1; mobile=$true}
    Wait-UI "document.documentElement.scrollWidth <= 400"
    Capture "06-narrow-detail.png"
    Click "Sign out"
    Wait-UI "!document.querySelector('#signin').hidden"
    Write-Output "Browser passed nine steps, keyboard focus, synthetic verification, explicit approval/application, bounded audit, responsive detail, redaction and logout."
    Close-FixtureBrowser
} finally {
    $socket.Dispose()
    $timeout.Dispose()
}
