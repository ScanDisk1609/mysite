function tri(e){e.preventDefault();e.stopPropagation();var d=e.target.closest('details');if(d)d.open=!d.open;}
function swapImg(el,src){document.getElementById('main-img').src=src;
 document.querySelectorAll('.thumb').forEach(function(i){i.classList.remove('active');});el.classList.add('active');}
function cmd(c,v){document.execCommand(c,false,v||null);}
function setBlock(t){document.execCommand('formatBlock',false,t);}
function insertLink(){var u=prompt('URL ссылки:','https://');if(u)document.execCommand('createLink',false,u);}
function resetEditor(){if(confirm('Очистить описание?'))document.getElementById('editor').innerHTML='';}
function syncEditor(){document.getElementById('description').value=document.getElementById('editor').innerHTML;}
